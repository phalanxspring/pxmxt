"""Historical lifecycle lookup batch-boundary regression."""

from contextlib import contextmanager
from datetime import timedelta

import pytest

from sqlalchemy import event, func, select

from app.database.models import (
    PortfolioAlertLifecycleRecord,
)
from app.database.repositories.lifecycle import (
    sync_alert_lifecycle,
)
from app.monitoring.models import (
    AlertCategory,
    AlertLifecycleStatus,
)
from tests.test_lifecycle_chronology import (
    T0,
    US,
    SECOND,
    snapshot,
)


BATCH_SIZE = 200

BOUNDARIES = (
    0,
    1,
    199,
    200,
    201,
    399,
    400,
    401,
    601,
    1001,
)

CATEGORIES = tuple(AlertCategory)

Record = PortfolioAlertLifecycleRecord


def make_keys(count):
    return tuple(
        sorted(
            (
                CATEGORIES[index % len(CATEGORIES)].value,
                "Historical batch regression",
                "SPY" if index % 2 == 0 else "QQQ",
                f"P{index:06d}",
            )
            for index in range(count)
        )
    )


def record_key(record):
    return (
        record.category,
        record.metric,
        record.underlying_symbol,
        record.position_id,
    )


def seed_resolved(session, keys, resolved_at=T0):
    session.add_all(
        Record(
            category=key[0],
            metric=key[1],
            underlying_symbol=key[2],
            position_id=key[3],
            status=AlertLifecycleStatus.RESOLVED.value,
            first_seen_at=resolved_at - 2 * SECOND,
            last_seen_at=resolved_at - SECOND,
            resolved_at=resolved_at,
        )
        for key in keys
    )

    session.flush()


def open_records(session):
    return session.scalars(
        select(Record).where(
            Record.resolved_at.is_(None)
        )
    ).all()


def total_records(session):
    return session.scalar(
        select(func.count()).select_from(Record)
    )


@contextmanager
def capture_historical_queries(session):
    statements = []

    bind = session.get_bind()

    def before_cursor_execute(
        conn,
        cursor,
        statement,
        parameters,
        context,
        executemany,
    ):
        normalized = " ".join(
            statement.lower().split()
        )

        if (
            "portfolio_alert_lifecycle" in normalized
            and "max(" in normalized
            and "group by" in normalized
        ):
            statements.append(
                (statement, parameters, executemany)
            )

    event.listen(
        bind,
        "before_cursor_execute",
        before_cursor_execute,
    )

    try:
        yield statements
    finally:
        event.remove(
            bind,
            "before_cursor_execute",
            before_cursor_execute,
        )


def assert_batches(statements, count):
    expected = (
        count + BATCH_SIZE - 1
    ) // BATCH_SIZE

    assert len(statements) == expected

    sizes = []

    for _, parameters, executemany in statements:
        assert not executemany
        assert len(parameters) <= 800
        assert len(parameters) % 4 == 0

        sizes.append(len(parameters) // 4)

    assert sum(sizes) == count

    assert sizes == [
        min(BATCH_SIZE, count - start)
        for start in range(0, count, BATCH_SIZE)
    ]


@pytest.mark.parametrize("count", BOUNDARIES)
@pytest.mark.parametrize(
    "workload",
    ("new", "recurring", "mixed"),
)
def test_historical_lookup_batch_boundaries(
    db_session,
    count,
    workload,
):
    keys = make_keys(count)

    if workload == "recurring":
        historical = keys
    elif workload == "mixed":
        historical = keys[::2]
    else:
        historical = ()

    seed_resolved(db_session, historical)
    db_session.commit()

    timestamp = T0 + US

    # Deliberately reverse the input order.
    result = snapshot(
        timestamp,
        tuple(reversed(keys)),
    )

    with capture_historical_queries(
        db_session
    ) as statements:
        changed = sync_alert_lifecycle(
            db_session,
            result,
        )

    assert changed == count

    assert_batches(statements, count)

    records = open_records(db_session)

    assert len(records) == count

    assert {
        record_key(record)
        for record in records
    } == set(keys)

    for record in records:
        assert record.first_seen_at == timestamp
        assert record.last_seen_at == timestamp
        assert record.status == (
            AlertLifecycleStatus.ACTIVE.value
        )

    assert total_records(db_session) == (
        count + len(historical)
    )


@pytest.mark.parametrize(
    "count",
    (199, 200, 201, 400, 401, 601),
)
def test_existing_open_identities_excluded(
    db_session,
    count,
):
    keys = make_keys(count)

    existing = keys[::2]
    incoming = keys[1::2]

    sync_alert_lifecycle(
        db_session,
        snapshot(T0, existing),
    )

    db_session.commit()

    original_ids = {
        record_key(record): record.id
        for record in open_records(db_session)
    }

    timestamp = T0 + SECOND

    with capture_historical_queries(
        db_session
    ) as statements:
        changed = sync_alert_lifecycle(
            db_session,
            snapshot(timestamp, keys),
        )

    assert changed == count

    assert_batches(statements, len(incoming))

    records = open_records(db_session)

    assert len(records) == count

    for record in records:
        key = record_key(record)

        assert record.last_seen_at == timestamp

        if key in original_ids:
            assert record.id == original_ids[key]
            assert record.first_seen_at == T0
        else:
            assert record.first_seen_at == timestamp


@pytest.mark.parametrize(
    "count",
    (1, 200, 201, 401),
)
def test_open_only_requires_no_historical_lookup(
    db_session,
    count,
):
    keys = make_keys(count)

    sync_alert_lifecycle(
        db_session,
        snapshot(T0, keys),
    )

    db_session.commit()

    with capture_historical_queries(
        db_session
    ) as statements:
        changed = sync_alert_lifecycle(
            db_session,
            snapshot(T0 + US, keys),
        )

    assert changed == count
    assert_batches(statements, 0)


@pytest.mark.parametrize(
    "invalid_index",
    (0, 199, 200, 399, 400, 600),
)
@pytest.mark.parametrize("offset", (-US, timedelta(0)))
def test_invalid_batch_is_atomic(
    db_session,
    invalid_index,
    offset,
):
    keys = make_keys(601)

    invalid_key = keys[invalid_index]

    existing_key = (
        AlertCategory.RISK_LIMIT.value,
        "Existing observation",
        "SPY",
        "EXISTING",
    )

    clearing_key = (
        AlertCategory.RISK_LIMIT.value,
        "Existing clearance",
        "SPY",
        "CLEARING",
    )

    sync_alert_lifecycle(
        db_session,
        snapshot(
            T0 - SECOND,
            (existing_key, clearing_key),
        ),
    )

    seed_resolved(
        db_session,
        (invalid_key,),
        resolved_at=T0,
    )

    db_session.commit()

    before = {
        record_key(record): (
            record.id,
            record.status,
            record.first_seen_at,
            record.last_seen_at,
            record.resolved_at,
        )
        for record in open_records(db_session)
    }

    before_count = total_records(db_session)

    timestamp = T0 + offset

    result = snapshot(
        timestamp,
        keys + (existing_key,),
        cleared=(clearing_key,),
    )

    with capture_historical_queries(
        db_session
    ) as statements:
        with pytest.raises(
            ValueError,
            match="previous resolution",
        ):
            sync_alert_lifecycle(
                db_session,
                result,
            )

    assert len(statements) == (
        invalid_index // BATCH_SIZE + 1
    )

    # Verify no partial mutation before rollback.
    assert not db_session.new
    assert not db_session.dirty
    assert not db_session.deleted

    after = {
        record_key(record): (
            record.id,
            record.status,
            record.first_seen_at,
            record.last_seen_at,
            record.resolved_at,
        )
        for record in open_records(db_session)
    }

    assert after == before

    assert total_records(db_session) == before_count

    # The same session can process a corrected cycle.
    corrected_at = T0 + US

    with capture_historical_queries(
        db_session
    ) as statements:
        changed = sync_alert_lifecycle(
            db_session,
            snapshot(
                corrected_at,
                keys + (existing_key,),
                cleared=(clearing_key,),
            ),
        )

    assert changed == len(keys) + 2

    assert_batches(statements, len(keys))

    assert len(open_records(db_session)) == (
        len(keys) + 1
    )


@pytest.mark.parametrize("category", CATEGORIES)
@pytest.mark.parametrize(
    "offset",
    (-US, timedelta(0), US),
)
def test_latest_resolution_controls_reappearance(
    db_session,
    category,
    offset,
):
    key = (
        category.value,
        "Latest resolution regression",
        "SPY",
        "P001",
    )

    seed_resolved(
        db_session,
        (key,),
        resolved_at=T0 - 10 * SECOND,
    )

    seed_resolved(
        db_session,
        (key,),
        resolved_at=T0,
    )

    db_session.commit()

    timestamp = T0 + offset

    if offset <= timedelta(0):
        with pytest.raises(
            ValueError,
            match="previous resolution",
        ):
            sync_alert_lifecycle(
                db_session,
                snapshot(timestamp, (key,)),
            )

        assert total_records(db_session) == 2
        assert open_records(db_session) == []

    else:
        assert sync_alert_lifecycle(
            db_session,
            snapshot(timestamp, (key,)),
        ) == 1

        assert total_records(db_session) == 3

        record = open_records(db_session)[0]

        assert record.first_seen_at == timestamp
        assert record_key(record) == key


@pytest.mark.parametrize(
    "different_field",
    (0, 1, 2, 3),
)
def test_historical_lookup_exact_identity(
    db_session,
    different_field,
):
    key = (
        AlertCategory.RISK_LIMIT.value,
        "Exact identity regression",
        "SPY",
        "P001",
    )

    alternatives = (
        AlertCategory.GREEK_EXPOSURE.value,
        "Other metric",
        "QQQ",
        " P001 ",
    )

    unrelated = list(key)

    unrelated[different_field] = (
        alternatives[different_field]
    )

    seed_resolved(
        db_session,
        (tuple(unrelated),),
        resolved_at=T0 + 10 * SECOND,
    )

    db_session.commit()

    # A later resolution belonging to another identity
    # must not block this new episode.
    assert sync_alert_lifecycle(
        db_session,
        snapshot(T0, (key,)),
    ) == 1

    records = open_records(db_session)

    assert len(records) == 1
    assert record_key(records[0]) == key


def test_composite_identity_not_cartesian_product(
    db_session,
):
    incoming = (
        (
            AlertCategory.RISK_LIMIT.value,
            "Composite A",
            "SPY",
            "P001",
        ),
        (
            AlertCategory.GREEK_EXPOSURE.value,
            "Composite B",
            "QQQ",
            "P002",
        ),
    )

    unrelated = (
        incoming[0][0],
        incoming[1][1],
        incoming[0][2],
        incoming[1][3],
    )

    seed_resolved(
        db_session,
        (unrelated,),
        resolved_at=T0 + SECOND,
    )

    db_session.commit()

    assert sync_alert_lifecycle(
        db_session,
        snapshot(T0, incoming),
    ) == 2

    assert {
        record_key(record)
        for record in open_records(db_session)
    } == set(incoming)


def test_sqlite_traditional_variable_limit(
    db_session,
):
    import sqlite3

    keys = make_keys(1001)

    seed_resolved(db_session, keys)
    db_session.commit()

    raw = (
        db_session.connection()
        .connection.driver_connection
    )

    previous_limit = raw.setlimit(
        sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER,
        999,
    )

    try:
        with capture_historical_queries(
            db_session
        ) as statements:
            changed = sync_alert_lifecycle(
                db_session,
                snapshot(T0 + US, keys),
            )

        assert changed == len(keys)

        assert_batches(statements, len(keys))

        assert len(open_records(db_session)) == len(keys)

    finally:
        raw.setlimit(
            sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER,
            previous_limit,
        )
