"""Regression coverage for historical change provenance migrations."""

import warnings

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from tests.test_monitoring_completeness_migration import (
    SNAPSHOT_INSERT,
    migration_database,
    migration_config,
)


PREVIOUS = "c8f42a91e603"
REVISION = "e7b31d94a602"

TABLE = "portfolio_alert_changes"
COLUMN = "previous_observation_snapshot_id"
CHECK = "previous_snapshot_id != current_snapshot_id"
INDEX = "ix_portfolio_alert_changes_previous_observation"
FK = "fk_alert_change_previous_observation"

CHANGE_INSERT = text("""
    INSERT INTO portfolio_alert_changes (
        id,
        previous_snapshot_id,
        current_snapshot_id,
        change_type,
        alert_key,
        message
    )
    VALUES (
        :id,
        :previous,
        :current,
        'worsened',
        '["greek_exposure","Gross gamma","SPY","P001"]',
        'Historical change'
    )
""")


def seed_snapshots(engine):
    with engine.begin() as connection:
        for number in range(1, 5):
            connection.execute(
                SNAPSHOT_INSERT,
                {"id": number},
            )


def insert_change(
    connection,
    *,
    record_id=1,
    previous=2,
    current=3,
):
    connection.execute(
        CHANGE_INSERT,
        {
            "id": record_id,
            "previous": previous,
            "current": current,
        },
    )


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

    if phase == "reupgraded":
        command.upgrade(config, REVISION)
        return

    raise ValueError(phase)


PHASES = (
    "original",
    "upgraded",
    "downgraded",
    "reupgraded",
)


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
            heads[0],
            "base",
        )
    }

    assert REVISION in ancestry


@pytest.mark.parametrize("phase", PHASES)
def test_original_check_constraint_preserved(
    migration_database,
    phase,
):
    config, engine = migration_database

    move_to_phase(config, phase)

    checks = inspect(engine).get_check_constraints(TABLE)

    matching = [
        item for item in checks
        if item["sqltext"] == CHECK
    ]

    assert len(matching) == 1


@pytest.mark.parametrize("phase", PHASES)
@pytest.mark.parametrize("snapshot_id", (1, 2, 3, 4))
def test_same_snapshot_change_rejected(
    migration_database,
    phase,
    snapshot_id,
):
    config, engine = migration_database

    move_to_phase(config, phase)
    seed_snapshots(engine)

    with pytest.raises(
        IntegrityError,
        match="CHECK constraint failed",
    ):
        with engine.begin() as connection:
            insert_change(
                connection,
                previous=snapshot_id,
                current=snapshot_id,
            )


@pytest.mark.parametrize("phase", PHASES)
def test_distinct_snapshot_change_accepted(
    migration_database,
    phase,
):
    config, engine = migration_database

    move_to_phase(config, phase)
    seed_snapshots(engine)

    with engine.begin() as connection:
        insert_change(connection)

        count = connection.execute(
            text(
                "SELECT COUNT(*) "
                "FROM portfolio_alert_changes"
            )
        ).scalar_one()

    assert count == 1


@pytest.mark.parametrize("phase", PHASES)
def test_original_unique_constraint_preserved(
    migration_database,
    phase,
):
    config, engine = migration_database

    move_to_phase(config, phase)
    seed_snapshots(engine)

    with engine.begin() as connection:
        insert_change(connection)

    with pytest.raises(
        IntegrityError,
        match="UNIQUE constraint failed",
    ):
        with engine.begin() as connection:
            insert_change(
                connection,
                record_id=2,
            )


@pytest.mark.parametrize("phase", PHASES)
@pytest.mark.parametrize(
    "previous,current",
    ((999, 3), (2, 999)),
)
def test_original_foreign_keys_preserved(
    migration_database,
    phase,
    previous,
    current,
):
    config, engine = migration_database

    move_to_phase(config, phase)
    seed_snapshots(engine)

    with pytest.raises(
        IntegrityError,
        match="FOREIGN KEY constraint failed",
    ):
        with engine.begin() as connection:
            insert_change(
                connection,
                previous=previous,
                current=current,
            )


@pytest.mark.parametrize("phase", PHASES)
def test_original_index_preserved(
    migration_database,
    phase,
):
    config, engine = migration_database

    move_to_phase(config, phase)

    indexes = {
        item["name"]: item
        for item in inspect(engine).get_indexes(TABLE)
    }

    original = indexes[
        "ix_portfolio_alert_changes_current"
    ]

    assert original["column_names"] == [
        "current_snapshot_id"
    ]

    assert not original["unique"]


@pytest.mark.parametrize("phase", PHASES)
def test_provenance_schema_presence(
    migration_database,
    phase,
):
    config, engine = migration_database

    move_to_phase(config, phase)

    inspector = inspect(engine)

    columns = {
        item["name"]: item
        for item in inspector.get_columns(TABLE)
    }

    indexes = {
        item["name"]: item
        for item in inspector.get_indexes(TABLE)
    }

    foreign_keys = {
        item["name"]: item
        for item in inspector.get_foreign_keys(TABLE)
    }

    if phase in ("original", "downgraded"):
        assert COLUMN not in columns
        assert INDEX not in indexes
        assert FK not in foreign_keys
        return

    assert columns[COLUMN]["nullable"]
    assert indexes[INDEX]["column_names"] == [COLUMN]
    assert not indexes[INDEX]["unique"]

    foreign_key = foreign_keys[FK]

    assert foreign_key["constrained_columns"] == [
        COLUMN
    ]

    assert foreign_key["referred_table"] == (
        "monitoring_snapshots"
    )

    assert foreign_key["referred_columns"] == ["id"]
    assert foreign_key["options"]["ondelete"] == "RESTRICT"


def test_legacy_change_and_provenance_roundtrip(
    migration_database,
):
    config, engine = migration_database

    command.upgrade(config, PREVIOUS)
    seed_snapshots(engine)

    with engine.begin() as connection:
        insert_change(connection)

        before = dict(
            connection.execute(
                text(
                    "SELECT * FROM portfolio_alert_changes"
                )
            ).mappings().one()
        )

    command.upgrade(config, REVISION)

    with engine.begin() as connection:
        after = dict(
            connection.execute(
                text(
                    "SELECT * FROM portfolio_alert_changes"
                )
            ).mappings().one()
        )

        assert after.pop(COLUMN) is None
        assert after == before

        connection.execute(text("""
            UPDATE portfolio_alert_changes
            SET previous_observation_snapshot_id = 1
            WHERE id = 1
        """))

        assert connection.execute(text("""
            SELECT
                previous_snapshot_id,
                current_snapshot_id,
                previous_observation_snapshot_id
            FROM portfolio_alert_changes
        """)).one() == (2, 3, 1)

    command.downgrade(config, PREVIOUS)

    with engine.connect() as connection:
        restored = dict(
            connection.execute(
                text(
                    "SELECT * FROM portfolio_alert_changes"
                )
            ).mappings().one()
        )

    assert restored == before

    command.upgrade(config, REVISION)

    with engine.connect() as connection:
        restored = dict(
            connection.execute(
                text(
                    "SELECT * FROM portfolio_alert_changes"
                )
            ).mappings().one()
        )

    assert restored.pop(COLUMN) is None
    assert restored == before


def test_invalid_provenance_reference_rejected(
    migration_database,
):
    config, engine = migration_database

    command.upgrade(config, REVISION)
    seed_snapshots(engine)

    with engine.begin() as connection:
        insert_change(connection)

    with pytest.raises(
        IntegrityError,
        match="FOREIGN KEY constraint failed",
    ):
        with engine.begin() as connection:
            connection.execute(text("""
                UPDATE portfolio_alert_changes
                SET previous_observation_snapshot_id = 999
                WHERE id = 1
            """))


def test_referenced_observation_cannot_be_deleted(
    migration_database,
):
    config, engine = migration_database

    command.upgrade(config, REVISION)
    seed_snapshots(engine)

    with engine.begin() as connection:
        insert_change(connection)

        connection.execute(text("""
            UPDATE portfolio_alert_changes
            SET previous_observation_snapshot_id = 1
            WHERE id = 1
        """))

    with pytest.raises(
        IntegrityError,
        match="FOREIGN KEY constraint failed",
    ):
        with engine.begin() as connection:
            connection.execute(text("""
                DELETE FROM monitoring_snapshots
                WHERE id = 1
            """))


def test_provenance_migration_orm_parity(
    migration_database,
):
    config, _ = migration_database

    command.upgrade(config, "head")
    command.check(config)


def test_no_unnamed_check_omission_warning(
    migration_database,
):
    config, _ = migration_database

    command.upgrade(config, PREVIOUS)

    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")

        command.upgrade(config, REVISION)
        command.downgrade(config, PREVIOUS)
        command.upgrade(config, REVISION)

    omitted = [
        str(item.message)
        for item in captured
        if "Unnamed CHECK constraint" in str(item.message)
        and TABLE in str(item.message)
    ]

    assert omitted == []
