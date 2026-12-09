"""Historical observation provenance persistence regression."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import MappingProxyType

import pytest

from sqlalchemy import event, func, select

from app.database.models import PortfolioAlertChangeRecord
from app.database.repositories.changes import save_alert_changes
from app.database.repositories.monitoring import save_monitoring_snapshot
from app.monitoring.change_detection import compare_monitoring_snapshots
from app.monitoring.models import (
    AlertCategory,
    AlertChangeType,
    AlertSeverity,
)

from tests.test_changes_repository import make_alert, make_result


START = datetime(2026, 12, 11, 18, 0, tzinfo=timezone.utc)

KEY = (
    "greek_exposure",
    "Gross gamma",
    "SPY",
    "P001",
)


def timestamp(seconds):
    return START + timedelta(seconds=seconds)


def alert(
    *,
    alert_id="historical",
    severity=AlertSeverity.CRITICAL,
    observed=1200.0,
    seconds=0,
    symbol="SPY",
    position_id="P001",
    metric="Gross gamma",
    category=AlertCategory.GREEK_EXPOSURE,
):
    return replace(
        make_alert(
            alert_id,
            metric,
            severity,
            observed,
            timestamp(seconds),
        ),
        category=category,
        underlying_symbol=symbol,
        position_id=position_id,
    )


def identity(item):
    return (
        item.category.value,
        item.metric,
        item.underlying_symbol or "",
        item.position_id or "",
    )


def records(session):
    return session.scalars(
        select(PortfolioAlertChangeRecord)
        .order_by(PortfolioAlertChangeRecord.id)
    ).all()


def count_changes(session):
    return session.scalar(
        select(func.count())
        .select_from(PortfolioAlertChangeRecord)
    )


def prepare_case(
    session,
    *,
    change_type=AlertChangeType.WORSENED,
    historical_alert=None,
    gap_seconds=10,
):
    old = historical_alert or alert()

    if change_type == AlertChangeType.WORSENED:
        current_alerts = (
            replace(
                old,
                alert_id="current",
                observed_value=1500.0,
                created_at=timestamp(gap_seconds + 1),
            ),
        )

    elif change_type == AlertChangeType.IMPROVED:
        current_alerts = (
            replace(
                old,
                alert_id="current",
                severity=AlertSeverity.WARNING,
                observed_value=800.0,
                created_at=timestamp(gap_seconds + 1),
            ),
        )

    elif change_type == AlertChangeType.RESOLVED:
        current_alerts = ()

    else:
        raise ValueError(change_type)

    historical_id = save_monitoring_snapshot(
        session,
        make_result(START, (old,)),
    )

    previous_id = save_monitoring_snapshot(
        session,
        make_result(timestamp(gap_seconds), ()),
    )

    current_result = make_result(
        timestamp(gap_seconds + 1),
        current_alerts,
    )

    current_id = save_monitoring_snapshot(
        session,
        current_result,
    )

    report = compare_monitoring_snapshots(
        make_result(timestamp(gap_seconds), (old,)),
        current_result,
    )

    assert report.change_count == 1
    assert report.changes[0].change_type == change_type

    return historical_id, previous_id, current_id, report


@pytest.mark.parametrize(
    "change_type",
    (
        AlertChangeType.WORSENED,
        AlertChangeType.IMPROVED,
        AlertChangeType.RESOLVED,
    ),
)
@pytest.mark.parametrize(
    "gap_seconds",
    (1, 60, 3600, 86400),
)
@pytest.mark.parametrize(
    "scope",
    (
        (None, None),
        ("SPY", None),
        ("SPY", "P001"),
        ("QQQ", " P001 "),
        ("SPY", "p001"),
    ),
)
def test_historical_provenance_roundtrip(
    db_session,
    change_type,
    gap_seconds,
    scope,
):
    old = alert(
        symbol=scope[0],
        position_id=scope[1],
    )

    historical, previous, current, report = prepare_case(
        db_session,
        change_type=change_type,
        historical_alert=old,
        gap_seconds=gap_seconds,
    )

    key = identity(old)

    assert save_alert_changes(
        db_session,
        previous,
        current,
        report,
        previous_observation_snapshot_ids={
            key: historical,
        },
    ) == 1

    db_session.commit()

    record, = records(db_session)

    assert record.previous_snapshot_id == previous
    assert record.current_snapshot_id == current
    assert record.previous_observation_snapshot_id == historical
    assert record.change_type == change_type.value
    assert tuple(record.alert_key) == key
    assert record.message == report.changes[0].message


@pytest.mark.parametrize(
    "sources",
    (None, {}, MappingProxyType({})),
)
def test_omitted_provenance_remains_null(
    db_session,
    sources,
):
    _, previous, current, report = prepare_case(db_session)

    assert save_alert_changes(
        db_session,
        previous,
        current,
        report,
        previous_observation_snapshot_ids=sources,
    ) == 1

    record, = records(db_session)

    assert record.previous_observation_snapshot_id is None


def test_read_only_mapping_supported(db_session):
    historical, previous, current, report = prepare_case(
        db_session
    )

    sources = MappingProxyType({KEY: historical})

    assert save_alert_changes(
        db_session,
        previous,
        current,
        report,
        previous_observation_snapshot_ids=sources,
    ) == 1

    record, = records(db_session)

    assert record.previous_observation_snapshot_id == historical


@pytest.mark.parametrize(
    "invalid",
    ([], (), "invalid", 1, True, object()),
)
def test_invalid_mapping_rejected(db_session, invalid):
    _, previous, current, report = prepare_case(db_session)

    with pytest.raises(TypeError, match="must be a mapping"):
        save_alert_changes(
            db_session,
            previous,
            current,
            report,
            previous_observation_snapshot_ids=invalid,
        )

    assert count_changes(db_session) == 0


@pytest.mark.parametrize(
    "invalid",
    (True, False, 0, -1, 1.0, "1", None),
)
def test_invalid_observation_id_rejected(
    db_session,
    invalid,
):
    _, previous, current, report = prepare_case(db_session)

    with pytest.raises(ValueError, match="must be positive"):
        save_alert_changes(
            db_session,
            previous,
            current,
            report,
            previous_observation_snapshot_ids={
                KEY: invalid,
            },
        )

    assert count_changes(db_session) == 0


@pytest.mark.parametrize(
    "invalid_key",
    (
        "Gross gamma",
        (),
        ("greek_exposure",),
        ("greek_exposure", "Gross gamma", "SPY"),
        ("greek_exposure", "Gross gamma", "SPY", "P001", ""),
        ("greek_exposure", "Gross gamma", "SPY", 1),
        ("greek_exposure", "Gross gamma", None, "P001"),
    ),
)
def test_invalid_identity_structure(
    db_session,
    invalid_key,
):
    historical, previous, current, report = prepare_case(
        db_session
    )

    with pytest.raises(
        ValueError,
        match="Invalid provenance alert identity",
    ):
        save_alert_changes(
            db_session,
            previous,
            current,
            report,
            previous_observation_snapshot_ids={
                invalid_key: historical,
            },
        )

    assert count_changes(db_session) == 0


@pytest.mark.parametrize(
    "invalid_key",
    (
        ("risk_limit", "Gross gamma", "SPY", "P001"),
        ("greek_exposure", "Gross delta", "SPY", "P001"),
        ("greek_exposure", "Gross gamma", "QQQ", "P001"),
        ("greek_exposure", "Gross gamma", "spy", "P001"),
        ("greek_exposure", "Gross gamma", "SPY", "p001"),
        ("greek_exposure", "Gross gamma", "SPY", " P001 "),
        ("greek_exposure", "Gross gamma", "SPY", ""),
        ("greek_exposure", "Gross gamma", "", ""),
    ),
)
def test_unrelated_identity_rejected(
    db_session,
    invalid_key,
):
    historical, previous, current, report = prepare_case(
        db_session
    )

    with pytest.raises(
        ValueError,
        match="does not match a report change",
    ):
        save_alert_changes(
            db_session,
            previous,
            current,
            report,
            previous_observation_snapshot_ids={
                invalid_key: historical,
            },
        )

    assert count_changes(db_session) == 0


@pytest.mark.parametrize(
    "updates",
    (
        {"alert_id": "different"},
        {"severity": AlertSeverity.INFO},
        {"message": "different message"},
        {"observed_value": 1199.0},
        {"threshold_value": 999.0},
        {"created_at": timestamp(1)},
        {"observed_value": None},
        {"threshold_value": None},
    ),
)
def test_altered_historical_alert_rejected(
    db_session,
    updates,
):
    historical, previous, current, report = prepare_case(
        db_session
    )

    original = report.changes[0]

    altered = replace(
        report,
        changes=(
            replace(
                original,
                previous_alert=replace(
                    original.previous_alert,
                    **updates,
                ),
            ),
        ),
    )

    with pytest.raises(
        ValueError,
        match="does not match previous alert",
    ):
        save_alert_changes(
            db_session,
            previous,
            current,
            altered,
            previous_observation_snapshot_ids={
                KEY: historical,
            },
        )

    assert count_changes(db_session) == 0


@pytest.mark.parametrize(
    "updates",
    (
        {"underlying_symbol": "QQQ"},
        {"position_id": "P002"},
        {"metric": "Gross delta"},
        {"category": AlertCategory.RISK_LIMIT},
    ),
)
def test_previous_alert_identity_mismatch(
    db_session,
    updates,
):
    historical, previous, current, report = prepare_case(
        db_session
    )

    change = report.changes[0]

    altered = replace(
        report,
        changes=(
            replace(
                change,
                previous_alert=replace(
                    change.previous_alert,
                    **updates,
                ),
            ),
        ),
    )

    with pytest.raises(
        ValueError,
        match="Previous alert identity does not match",
    ):
        save_alert_changes(
            db_session,
            previous,
            current,
            altered,
            previous_observation_snapshot_ids={
                KEY: historical,
            },
        )

    assert count_changes(db_session) == 0


@pytest.mark.parametrize(
    "source_kind",
    ("missing", "empty", "current", "future"),
)
def test_invalid_historical_source(
    db_session,
    source_kind,
):
    _, previous, current, report = prepare_case(db_session)

    if source_kind == "missing":
        source = 999999

    elif source_kind == "empty":
        source = previous

    elif source_kind == "current":
        source = current

    else:
        source = save_monitoring_snapshot(
            db_session,
            make_result(timestamp(100), (alert(),)),
        )

    with pytest.raises(ValueError):
        save_alert_changes(
            db_session,
            previous,
            current,
            report,
            previous_observation_snapshot_ids={
                KEY: source,
            },
        )

    assert count_changes(db_session) == 0


def test_future_observation_rejected_by_chronology(
    db_session,
):
    _, previous, current, report = prepare_case(db_session)

    future = save_monitoring_snapshot(
        db_session,
        make_result(timestamp(100), (alert(),)),
    )

    with pytest.raises(
        ValueError,
        match="later than the previous monitoring cycle",
    ):
        save_alert_changes(
            db_session,
            previous,
            current,
            report,
            previous_observation_snapshot_ids={
                KEY: future,
            },
        )

    assert count_changes(db_session) == 0


def test_immediate_previous_observation_supported(db_session):
    old = alert()

    previous_result = make_result(START, (old,))

    current_result = make_result(
        timestamp(1),
        (
            replace(
                old,
                observed_value=1500.0,
                created_at=timestamp(1),
            ),
        ),
    )

    previous = save_monitoring_snapshot(
        db_session,
        previous_result,
    )

    current = save_monitoring_snapshot(
        db_session,
        current_result,
    )

    report = compare_monitoring_snapshots(
        previous_result,
        current_result,
    )

    assert save_alert_changes(
        db_session,
        previous,
        current,
        report,
        previous_observation_snapshot_ids={
            KEY: previous,
        },
    ) == 1

    record, = records(db_session)

    assert record.previous_observation_snapshot_id == previous


def test_new_alert_cannot_have_historical_provenance(
    db_session,
):
    historical, previous, current, _ = prepare_case(
        db_session
    )

    report = compare_monitoring_snapshots(
        make_result(timestamp(10), ()),
        make_result(
            timestamp(11),
            (alert(seconds=11),),
        ),
    )

    assert report.changes[0].change_type == AlertChangeType.NEW

    with pytest.raises(
        ValueError,
        match="requires a previous alert",
    ):
        save_alert_changes(
            db_session,
            previous,
            current,
            report,
            previous_observation_snapshot_ids={
                KEY: historical,
            },
        )

    assert count_changes(db_session) == 0


def test_missing_previous_alert_rejected(db_session):
    historical, previous, current, report = prepare_case(
        db_session
    )

    altered = replace(
        report,
        changes=(
            replace(
                report.changes[0],
                previous_alert=None,
            ),
        ),
    )

    with pytest.raises(
        ValueError,
        match="requires a previous alert",
    ):
        save_alert_changes(
            db_session,
            previous,
            current,
            altered,
            previous_observation_snapshot_ids={
                KEY: historical,
            },
        )

    assert count_changes(db_session) == 0


def test_ambiguous_historical_observation_rejected(db_session):
    _, previous, current, report = prepare_case(db_session)

    old = alert()

    ambiguous = save_monitoring_snapshot(
        db_session,
        make_result(
            START,
            (
                old,
                replace(old, alert_id="duplicate-identity"),
            ),
        ),
    )

    with pytest.raises(
        ValueError,
        match="Ambiguous historical alert observation",
    ):
        save_alert_changes(
            db_session,
            previous,
            current,
            report,
            previous_observation_snapshot_ids={
                KEY: ambiguous,
            },
        )

    assert count_changes(db_session) == 0


@pytest.mark.parametrize("partial", (False, True))
def test_mixed_observation_sources(db_session, partial):
    first = alert(position_id="P001")
    second = alert(
        alert_id="second",
        position_id="P002",
        seconds=1,
    )

    first_id = save_monitoring_snapshot(
        db_session,
        make_result(START, (first,)),
    )

    second_id = save_monitoring_snapshot(
        db_session,
        make_result(timestamp(1), (second,)),
    )

    previous = save_monitoring_snapshot(
        db_session,
        make_result(timestamp(2), ()),
    )

    current_result = make_result(
        timestamp(3),
        (
            replace(
                first,
                observed_value=1500.0,
                created_at=timestamp(3),
            ),
            replace(
                second,
                observed_value=1600.0,
                created_at=timestamp(3),
            ),
        ),
    )

    current = save_monitoring_snapshot(
        db_session,
        current_result,
    )

    report = compare_monitoring_snapshots(
        make_result(timestamp(2), (first, second)),
        current_result,
    )

    sources = {identity(first): first_id}

    if not partial:
        sources[identity(second)] = second_id

    assert save_alert_changes(
        db_session,
        previous,
        current,
        report,
        previous_observation_snapshot_ids=sources,
    ) == 2

    restored = {
        tuple(record.alert_key):
            record.previous_observation_snapshot_id
        for record in records(db_session)
    }

    assert restored == {
        identity(first): first_id,
        identity(second): None if partial else second_id,
    }


def test_invalid_source_prevents_all_change_inserts(db_session):
    first = alert(position_id="P001")
    second = alert(
        alert_id="second",
        position_id="P002",
    )

    historical = save_monitoring_snapshot(
        db_session,
        make_result(START, (first, second)),
    )

    previous = save_monitoring_snapshot(
        db_session,
        make_result(timestamp(1), ()),
    )

    current_result = make_result(
        timestamp(2),
        (
            replace(first, observed_value=1500.0),
            replace(second, observed_value=1600.0),
        ),
    )

    current = save_monitoring_snapshot(
        db_session,
        current_result,
    )

    report = compare_monitoring_snapshots(
        make_result(timestamp(1), (first, second)),
        current_result,
    )

    with pytest.raises(ValueError):
        save_alert_changes(
            db_session,
            previous,
            current,
            report,
            previous_observation_snapshot_ids={
                identity(first): historical,
                identity(second): 999999,
            },
        )

    assert count_changes(db_session) == 0


def test_caller_can_roll_back_provenance(db_session):
    historical, previous, current, report = prepare_case(
        db_session
    )

    db_session.commit()

    save_alert_changes(
        db_session,
        previous,
        current,
        report,
        previous_observation_snapshot_ids={
            KEY: historical,
        },
    )

    assert count_changes(db_session) == 1

    db_session.rollback()

    assert count_changes(db_session) == 0


@pytest.mark.parametrize(
    "size",
    (1, 399, 400, 401, 801),
)
def test_historical_query_batching(db_session, size):
    historical_alerts = []
    current_alerts = []
    sources = {}

    for index in range(size):
        old = alert(
            alert_id=f"historical-{index}",
            position_id=f"P{index:05d}",
            seconds=index,
        )

        historical = save_monitoring_snapshot(
            db_session,
            make_result(timestamp(index), (old,)),
        )

        historical_alerts.append(old)

        current_alerts.append(
            replace(
                old,
                alert_id=f"current-{index}",
                observed_value=1500.0,
                created_at=timestamp(size + 1),
            )
        )

        sources[identity(old)] = historical

    previous = save_monitoring_snapshot(
        db_session,
        make_result(timestamp(size), ()),
    )

    current_result = make_result(
        timestamp(size + 1),
        tuple(current_alerts),
    )

    current = save_monitoring_snapshot(
        db_session,
        current_result,
    )

    report = compare_monitoring_snapshots(
        make_result(
            timestamp(size),
            tuple(historical_alerts),
        ),
        current_result,
    )

    queries = []
    connection = db_session.connection()

    def capture(
        conn,
        cursor,
        statement,
        parameters,
        context,
        executemany,
    ):
        normalized = " ".join(statement.lower().split())

        if (
            normalized.startswith("select")
            and "join portfolio_alerts" in normalized
            and "monitoring_snapshots.id in" in normalized
        ):
            queries.append(statement)

    event.listen(
        connection,
        "before_cursor_execute",
        capture,
    )

    try:
        saved = save_alert_changes(
            db_session,
            previous,
            current,
            report,
            previous_observation_snapshot_ids=sources,
        )
    finally:
        event.remove(
            connection,
            "before_cursor_execute",
            capture,
        )

    assert saved == size
    assert len(queries) == (size + 399) // 400

    restored = {
        tuple(record.alert_key):
            record.previous_observation_snapshot_id
        for record in records(db_session)
    }

    assert restored == sources
