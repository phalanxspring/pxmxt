"""Regression coverage for resolved lifecycle indexing."""

import pytest

from alembic import command
from alembic.script import ScriptDirectory

from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from tests.test_monitoring_completeness_migration import (
    migration_database,
    migration_config,
)


PREVIOUS = "e7b31d94a602"
REVISION = "f2a84c71d905"

TABLE = "portfolio_alert_lifecycle"

INDEX = "ix_portfolio_alert_lifecycle_resolved_identity"
OPEN_INDEX = "uq_portfolio_alert_lifecycle_open_identity"
STATUS_INDEX = "ix_portfolio_alert_lifecycle_status_last_seen"

COLUMNS = [
    "category",
    "metric",
    "underlying_symbol",
    "position_id",
    "resolved_at",
]

PHASES = (
    "original",
    "upgraded",
    "downgraded",
    "reupgraded",
)

TIMESTAMP = "2026-12-11 20:00:00.000000"
RESOLVED = "2026-12-11 20:30:00.000000"

INSERT = text("""
    INSERT INTO portfolio_alert_lifecycle (
        id,
        category,
        metric,
        underlying_symbol,
        position_id,
        status,
        first_seen_at,
        last_seen_at,
        acknowledged_at,
        acknowledged_by,
        resolved_at
    )
    VALUES (
        :id,
        :category,
        :metric,
        :symbol,
        :position,
        :status,
        :first_seen,
        :last_seen,
        :acknowledged_at,
        :acknowledged_by,
        :resolved_at
    )
""")


def insert_episode(
    connection,
    *,
    record_id,
    status="resolved",
    category="greek_exposure",
    metric="Gross gamma",
    symbol="SPY",
    position="P001",
    **overrides,
):
    values = {
        "id": record_id,
        "category": category,
        "metric": metric,
        "symbol": symbol,
        "position": position,
        "status": status,
        "first_seen": TIMESTAMP,
        "last_seen": TIMESTAMP,
        "acknowledged_at": (
            TIMESTAMP if status == "acknowledged"
            else None
        ),
        "acknowledged_by": (
            "regression" if status == "acknowledged"
            else None
        ),
        "resolved_at": (
            RESOLVED if status == "resolved"
            else None
        ),
    }

    values.update(overrides)

    connection.execute(INSERT, values)


def move_to_phase(config, phase):
    command.upgrade(config, PREVIOUS)

    if phase == "original":
        return

    command.upgrade(config, REVISION)

    if phase == "upgraded":
        return

    command.downgrade(config, PREVIOUS)

    if phase == "downgraded":
        return

    command.upgrade(config, REVISION)

    if phase != "reupgraded":
        raise ValueError(phase)


def indexes_for(engine):
    return {
        item["name"]: item
        for item in inspect(engine).get_indexes(TABLE)
    }


def stored_rows(engine):
    with engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT * FROM portfolio_alert_lifecycle "
                "ORDER BY id"
            )
        ).all()


def test_revision_ancestry():
    scripts = ScriptDirectory.from_config(
        migration_config()
    )

    revision = scripts.get_revision(REVISION)

    assert revision.down_revision == PREVIOUS

    heads = scripts.get_heads()

    assert len(heads) == 1

    ancestry = {
        item.revision
        for item in scripts.iterate_revisions(
            heads[0], "base"
        )
    }

    assert REVISION in ancestry


@pytest.mark.parametrize("phase", PHASES)
def test_index_schema(migration_database, phase):
    config, engine = migration_database

    move_to_phase(config, phase)

    indexes = indexes_for(engine)

    expected = {OPEN_INDEX, STATUS_INDEX}

    if phase in ("upgraded", "reupgraded"):
        expected.add(INDEX)

    assert set(indexes) == expected

    if INDEX not in expected:
        return

    index = indexes[INDEX]

    assert index["column_names"] == COLUMNS
    assert not index["unique"]

    assert str(
        index["dialect_options"]["sqlite_where"]
    ) == "resolved_at IS NOT NULL"


@pytest.mark.parametrize("phase", PHASES)
def test_existing_indexes_preserved(
    migration_database, phase
):
    config, engine = migration_database

    move_to_phase(config, phase)

    indexes = indexes_for(engine)

    assert indexes[OPEN_INDEX]["unique"]

    assert indexes[OPEN_INDEX]["column_names"] == (
        COLUMNS[:-1]
    )

    assert str(
        indexes[OPEN_INDEX]
        ["dialect_options"]["sqlite_where"]
    ) == "resolved_at IS NULL"

    assert not indexes[STATUS_INDEX]["unique"]

    assert indexes[STATUS_INDEX]["column_names"] == [
        "status", "last_seen_at"
    ]


@pytest.mark.parametrize("phase", PHASES)
@pytest.mark.parametrize(
    "first_status", ("active", "acknowledged")
)
@pytest.mark.parametrize(
    "second_status", ("active", "acknowledged")
)
def test_duplicate_open_identity_rejected(
    migration_database,
    phase,
    first_status,
    second_status,
):
    config, engine = migration_database

    move_to_phase(config, phase)

    with engine.begin() as connection:
        insert_episode(
            connection,
            record_id=1,
            status=first_status,
        )

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            insert_episode(
                connection,
                record_id=2,
                status=second_status,
            )

    assert len(stored_rows(engine)) == 1


@pytest.mark.parametrize("phase", PHASES)
@pytest.mark.parametrize(
    "open_status", ("active", "acknowledged")
)
def test_resolved_identity_reuse(
    migration_database, phase, open_status
):
    config, engine = migration_database

    move_to_phase(config, phase)

    with engine.begin() as connection:
        for number in range(1, 6):
            insert_episode(
                connection,
                record_id=number,
            )

        insert_episode(
            connection,
            record_id=6,
            status=open_status,
        )

    assert len(stored_rows(engine)) == 6


@pytest.mark.parametrize("phase", PHASES)
@pytest.mark.parametrize(
    "overrides",
    (
        {"category": "risk_limit"},
        {"metric": "Gross delta"},
        {"symbol": "QQQ"},
        {"position": "P002"},
        {"position": " P001 "},
    ),
)
def test_exact_identity_preserved(
    migration_database, phase, overrides
):
    config, engine = migration_database

    move_to_phase(config, phase)

    with engine.begin() as connection:
        insert_episode(
            connection,
            record_id=1,
            status="active",
        )

        insert_episode(
            connection,
            record_id=2,
            status="active",
            **overrides,
        )

    assert len(stored_rows(engine)) == 2


@pytest.mark.parametrize("phase", PHASES)
@pytest.mark.parametrize(
    "invalid",
    (
        {"status": "invalid"},
        {"status": "resolved", "resolved_at": None},
        {"status": "active", "resolved_at": RESOLVED},
        {"status": "acknowledged", "resolved_at": RESOLVED},
        {"acknowledged_at": TIMESTAMP},
        {"acknowledged_by": "regression"},
    ),
)
def test_existing_constraints_preserved(
    migration_database, phase, invalid
):
    config, engine = migration_database

    move_to_phase(config, phase)

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            insert_episode(
                connection,
                record_id=1,
                **invalid,
            )

    assert stored_rows(engine) == []


@pytest.mark.parametrize("cycles", (1, 3, 5))
def test_historical_data_preserved(
    migration_database, cycles
):
    config, engine = migration_database

    command.upgrade(config, PREVIOUS)

    with engine.begin() as connection:
        for number in range(1, 101):
            insert_episode(
                connection,
                record_id=number,
            )

        insert_episode(
            connection,
            record_id=101,
            status="active",
        )

        insert_episode(
            connection,
            record_id=102,
            status="acknowledged",
            position="P002",
        )

    original = stored_rows(engine)

    assert len(original) == 102

    for _ in range(cycles):
        command.upgrade(config, REVISION)

        assert INDEX in indexes_for(engine)
        assert stored_rows(engine) == original

        command.downgrade(config, PREVIOUS)

        assert INDEX not in indexes_for(engine)
        assert stored_rows(engine) == original

    command.upgrade(config, REVISION)

    assert stored_rows(engine) == original


@pytest.mark.parametrize("phase", ("upgraded", "reupgraded"))
@pytest.mark.parametrize("history_size", (100, 1000, 10000))
def test_historical_query_plan(
    migration_database, phase, history_size
):
    config, engine = migration_database

    move_to_phase(config, phase)

    with engine.begin() as connection:
        for number in range(1, history_size + 1):
            insert_episode(
                connection,
                record_id=number,
                position=f"P{number:08d}",
            )

        parameters = {
            "category": "greek_exposure",
            "metric": "Gross gamma",
            "symbol": "SPY",
            "position": "P00000001",
        }

        query = """
            SELECT MAX(resolved_at)
            FROM portfolio_alert_lifecycle
            WHERE resolved_at IS NOT NULL
              AND category = :category
              AND metric = :metric
              AND underlying_symbol = :symbol
              AND position_id = :position
        """

        plan = connection.execute(
            text("EXPLAIN QUERY PLAN " + query),
            parameters,
        ).all()

        assert any(
            INDEX in row[-1]
            for row in plan
        ), plan

        assert connection.execute(
            text(query), parameters
        ).scalar_one() == RESOLVED


def test_fresh_database_orm_parity(migration_database):
    config, _ = migration_database

    command.upgrade(config, "head")
    command.check(config)


def test_reupgraded_database_orm_parity(
    migration_database,
):
    config, _ = migration_database

    command.upgrade(config, PREVIOUS)
    command.upgrade(config, REVISION)
    command.downgrade(config, PREVIOUS)
    command.upgrade(config, "head")

    command.check(config)


def test_database_integrity(migration_database):
    config, engine = migration_database

    command.upgrade(config, "head")

    with engine.connect() as connection:
        assert connection.exec_driver_sql(
            "PRAGMA integrity_check"
        ).scalar_one() == "ok"

        assert connection.exec_driver_sql(
            "PRAGMA foreign_key_check"
        ).all() == []
