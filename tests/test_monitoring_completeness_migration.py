"""Regression coverage for persistent monitoring completeness."""

from pathlib import Path

import pytest

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from sqlalchemy import (
    create_engine,
    event,
    inspect,
    text,
)

from sqlalchemy.exc import IntegrityError


PREVIOUS = "bde1e1719d76"
REVISION = "c8f42a91e603"

ROOT = Path(__file__).resolve().parents[1]

EVIDENCE_TABLE = "monitoring_evaluation_evidence"

SNAPSHOT_INSERT = text("""
    INSERT INTO monitoring_snapshots (
        id,
        evaluated_at,
        alert_count,
        critical_count,
        warning_count,
        info_count
    )
    VALUES (
        :id,
        '2026-12-08 12:00:00',
        0, 0, 0, 0
    )
""")

EVIDENCE_INSERT = text("""
    INSERT INTO monitoring_evaluation_evidence (
        snapshot_id,
        category,
        metric,
        underlying_symbol,
        position_id,
        state,
        diagnostic,
        condition_cleared
    )
    VALUES (
        :snapshot_id,
        :category,
        :metric,
        :symbol,
        :position,
        :state,
        :diagnostic,
        :cleared
    )
""")

VALID = {
    "snapshot_id": 1,
    "category": "greek_exposure",
    "metric": "Gross gamma",
    "symbol": "SPY",
    "position": "P001",
    "state": "evaluated",
    "diagnostic": "Risk limit passed.",
    "cleared": True,
}


def migration_config():
    config = Config(str(ROOT / "alembic.ini"))

    config.set_main_option(
        "script_location",
        str(ROOT / "migrations"),
    )

    return config


@pytest.fixture
def migration_database(tmp_path, monkeypatch):
    database = tmp_path / "migration-test.db"

    assert not database.exists()

    url = f"sqlite:///{database}"

    monkeypatch.setenv("DATABASE_URL", url)

    config = migration_config()

    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):
        cursor = connection.cursor()

        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    assert engine.url.get_backend_name() == "sqlite"

    assert Path(engine.url.database).resolve() == (
        database.resolve()
    )

    try:
        yield config, engine
    finally:
        engine.dispose()


@pytest.fixture
def migrated_database(migration_database):
    config, engine = migration_database

    command.upgrade(config, REVISION)

    with engine.begin() as connection:
        connection.execute(
            SNAPSHOT_INSERT,
            {"id": 1},
        )

        connection.execute(text("""
            UPDATE monitoring_snapshots
            SET has_completeness = true
            WHERE id = 1
        """))

    return config, engine


def insert_evidence(connection, **overrides):
    connection.execute(
        EVIDENCE_INSERT,
        {**VALID, **overrides},
    )


def evidence_count(engine):
    with engine.connect() as connection:
        return connection.execute(text("""
            SELECT COUNT(*)
            FROM monitoring_evaluation_evidence
        """)).scalar_one()


def test_migration_revision_chain():
    scripts = ScriptDirectory.from_config(
        migration_config()
    )

    heads = scripts.get_heads()

    assert len(heads) == 1

    ancestry = {
        item.revision
        for item in scripts.iterate_revisions(
            heads[0],
            "base",
        )
    }

    assert REVISION in ancestry

    revision = scripts.get_revision(REVISION)

    assert revision.down_revision == PREVIOUS


def test_upgrade_preserves_legacy_snapshot(
    migration_database,
):
    config, engine = migration_database

    command.upgrade(config, PREVIOUS)

    with engine.begin() as connection:
        connection.execute(
            SNAPSHOT_INSERT,
            {"id": 1},
        )

        before = connection.execute(text("""
            SELECT *
            FROM monitoring_snapshots
            WHERE id = 1
        """)).mappings().one()

        before = dict(before)

    command.upgrade(config, REVISION)

    with engine.connect() as connection:
        after = dict(
            connection.execute(text("""
                SELECT *
                FROM monitoring_snapshots
                WHERE id = 1
            """)).mappings().one()
        )

    assert after.pop("has_completeness") == 0
    assert after == before

    assert evidence_count(engine) == 0


def test_explicit_empty_completeness(
    migrated_database,
):
    _, engine = migrated_database

    with engine.begin() as connection:
        connection.execute(
            SNAPSHOT_INSERT,
            {"id": 2},
        )

        rows = connection.execute(text("""
            SELECT id, has_completeness
            FROM monitoring_snapshots
            ORDER BY id
        """)).all()

    assert rows == [(1, 1), (2, 0)]

    assert evidence_count(engine) == 0


@pytest.mark.parametrize(
    "state,diagnostic,cleared",
    (
        ("evaluated", None, False),
        ("evaluated", "Evaluated.", False),
        ("evaluated", "Clearance verified.", True),
        ("unavailable", "Calendar unavailable.", False),
        ("not_evaluated", None, False),
        ("not_evaluated", "Not requested.", False),
    ),
)
def test_valid_evidence_states(
    migrated_database,
    state,
    diagnostic,
    cleared,
):
    _, engine = migrated_database

    with engine.begin() as connection:
        insert_evidence(
            connection,
            state=state,
            diagnostic=diagnostic,
            cleared=cleared,
        )

        row = connection.execute(text("""
            SELECT state, diagnostic, condition_cleared
            FROM monitoring_evaluation_evidence
        """)).one()

    assert row == (
        state,
        diagnostic,
        int(cleared),
    )


@pytest.mark.parametrize(
    "overrides",
    (
        {"state": "invalid"},
        {"state": "unavailable"},
        {"state": "not_evaluated"},
        {"diagnostic": None},
        {
            "state": "unavailable",
            "diagnostic": None,
            "cleared": False,
        },
        {"symbol": ""},
        {"metric": ""},
        {"metric": " "},
        {"symbol": " "},
        {"position": " "},
        {"diagnostic": ""},
        {"diagnostic": " "},
        {"snapshot_id": 99999},
        {"category": None},
        {"metric": None},
        {"symbol": None},
        {"position": None},
        {"state": None},
        {"cleared": None},
    ),
)
def test_invalid_evidence_rejected(
    migrated_database,
    overrides,
):
    _, engine = migrated_database

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            insert_evidence(
                connection,
                **overrides,
            )

    assert evidence_count(engine) == 0


def test_duplicate_identity_rejected(
    migrated_database,
):
    _, engine = migrated_database

    with engine.begin() as connection:
        insert_evidence(connection)

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            insert_evidence(
                connection,
                diagnostic="Different diagnostic.",
            )

    assert evidence_count(engine) == 1


@pytest.mark.parametrize(
    "overrides",
    (
        {"category": "expiration"},
        {"metric": "Gross theta"},
        {"symbol": "QQQ"},
        {"position": "P002"},
        {"position": "p001"},
        {"position": " P001 "},
        {"position": ""},
        {"symbol": "", "position": ""},
    ),
)
def test_distinct_identity_preserved(
    migrated_database,
    overrides,
):
    _, engine = migrated_database

    with engine.begin() as connection:
        insert_evidence(connection)

        insert_evidence(
            connection,
            **overrides,
        )

        rows = connection.execute(text("""
            SELECT
                category,
                metric,
                underlying_symbol,
                position_id
            FROM monitoring_evaluation_evidence
            ORDER BY id
        """)).all()

    def identity(values):
        return (
            values["category"],
            values["metric"],
            values["symbol"],
            values["position"],
        )

    assert rows == [
        identity(VALID),
        identity({**VALID, **overrides}),
    ]


def test_same_identity_allowed_across_snapshots(
    migrated_database,
):
    _, engine = migrated_database

    with engine.begin() as connection:
        connection.execute(
            SNAPSHOT_INSERT,
            {"id": 2},
        )

        connection.execute(text("""
            UPDATE monitoring_snapshots
            SET has_completeness = true
            WHERE id = 2
        """))

        insert_evidence(connection)

        insert_evidence(
            connection,
            snapshot_id=2,
        )

    assert evidence_count(engine) == 2


def test_foreign_key_cascade(
    migrated_database,
):
    _, engine = migrated_database

    with engine.begin() as connection:
        connection.execute(
            SNAPSHOT_INSERT,
            {"id": 2},
        )

        connection.execute(text("""
            UPDATE monitoring_snapshots
            SET has_completeness = true
            WHERE id = 2
        """))

        insert_evidence(connection)

        insert_evidence(
            connection,
            position="P002",
        )

        insert_evidence(
            connection,
            snapshot_id=2,
        )

        connection.execute(text("""
            DELETE FROM monitoring_snapshots
            WHERE id = 1
        """))

        rows = connection.execute(text("""
            SELECT snapshot_id
            FROM monitoring_evaluation_evidence
        """)).all()

    assert rows == [(2,)]


def test_database_constraints_present(
    migrated_database,
):
    _, engine = migrated_database

    inspector = inspect(engine)

    constraints = {
        item["name"]
        for item in inspector.get_check_constraints(
            EVIDENCE_TABLE
        )
    }

    assert constraints == {
        "ck_monitoring_evidence_state",
        "ck_monitoring_evidence_metric",
        "ck_monitoring_evidence_scope",
        "ck_monitoring_evidence_symbol",
        "ck_monitoring_evidence_position",
        "ck_monitoring_evidence_diagnostic",
        "ck_monitoring_evidence_unavailable",
        "ck_monitoring_evidence_clearance",
    }

    unique = inspector.get_unique_constraints(
        EVIDENCE_TABLE
    )

    assert any(
        item["name"] == "uq_monitoring_evidence_identity"
        and item["column_names"] == [
            "snapshot_id",
            "category",
            "metric",
            "underlying_symbol",
            "position_id",
        ]
        for item in unique
    )

    foreign_keys = inspector.get_foreign_keys(
        EVIDENCE_TABLE
    )

    assert any(
        item["referred_table"] == "monitoring_snapshots"
        and item["constrained_columns"] == ["snapshot_id"]
        and item["options"].get("ondelete") == "CASCADE"
        for item in foreign_keys
    )


def test_orm_migration_parity(
    migrated_database,
):
    config, _ = migrated_database

    command.upgrade(config, "head")
    command.check(config)


def test_downgrade_and_reupgrade(
    migrated_database,
):
    config, engine = migrated_database

    with engine.begin() as connection:
        insert_evidence(connection)

        connection.execute(
            SNAPSHOT_INSERT,
            {"id": 2},
        )

    command.downgrade(config, PREVIOUS)

    inspector = inspect(engine)

    assert EVIDENCE_TABLE not in (
        inspector.get_table_names()
    )

    assert "has_completeness" not in {
        item["name"]
        for item in inspector.get_columns(
            "monitoring_snapshots"
        )
    }

    with engine.connect() as connection:
        ids = connection.execute(text("""
            SELECT id
            FROM monitoring_snapshots
            ORDER BY id
        """)).scalars().all()

    assert ids == [1, 2]

    command.upgrade(config, REVISION)

    with engine.connect() as connection:
        rows = connection.execute(text("""
            SELECT id, has_completeness
            FROM monitoring_snapshots
            ORDER BY id
        """)).all()

    assert rows == [(1, 0), (2, 0)]

    assert evidence_count(engine) == 0

    command.upgrade(config, "head")
    command.check(config)
