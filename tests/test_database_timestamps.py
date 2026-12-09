from datetime import (
    datetime,
    timedelta,
    timezone,
    tzinfo,
)
from zoneinfo import ZoneInfo

import pytest

from sqlalchemy import (
    Column,
    Integer,
    MetaData,
    Table,
    create_engine,
    insert,
    select,
)
from sqlalchemy.dialects import postgresql, sqlite

from app.database.types import UTCDateTime


UTC = timezone.utc

TIMESTAMP = datetime(
    2026, 12, 11, 20, 59, 59, 123456,
    tzinfo=UTC,
)

DIALECTS = (
    sqlite.dialect(),
    postgresql.dialect(),
)

ZONES = (
    UTC,
    ZoneInfo("America/New_York"),
    ZoneInfo("Pacific/Honolulu"),
    ZoneInfo("Asia/Tokyo"),
    timezone(timedelta(hours=5, minutes=30)),
    timezone(timedelta(hours=5, minutes=45)),
)


class MissingOffset(tzinfo):
    def utcoffset(self, dt):
        return None


class InvalidOffset(tzinfo):
    def utcoffset(self, dt):
        return timedelta(hours=25)


INVALID_TIMESTAMPS = (
    False,
    0,
    1.5,
    "",
    "2026-12-11T20:59:59Z",
    TIMESTAMP.replace(tzinfo=MissingOffset()),
    TIMESTAMP.replace(tzinfo=InvalidOffset()),
    datetime.min.replace(
        tzinfo=timezone(timedelta(hours=1)),
    ),
    datetime.max.replace(
        tzinfo=timezone(timedelta(hours=-1)),
    ),
)


@pytest.mark.parametrize(
    "dialect", DIALECTS, ids=lambda item: item.name
)
@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("microsecond", (0, 1, 123456, 999999))
def test_database_bind_normalizes_utc(
    dialect, zone, microsecond
):
    expected = TIMESTAMP.replace(
        microsecond=microsecond,
    )

    value = expected.astimezone(zone)

    stored = UTCDateTime().process_bind_param(
        value, dialect
    )

    if dialect.name == "sqlite":
        assert stored.tzinfo is None
        assert stored == expected.replace(tzinfo=None)
    else:
        assert stored.tzinfo is UTC
        assert stored == expected


@pytest.mark.parametrize(
    "dialect", DIALECTS, ids=lambda item: item.name
)
@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("microsecond", (0, 1, 123456, 999999))
def test_database_result_normalizes_utc(
    dialect, zone, microsecond
):
    expected = TIMESTAMP.replace(
        microsecond=microsecond,
    )

    value = expected.astimezone(zone)

    result = UTCDateTime().process_result_value(
        value, dialect
    )

    assert result == expected
    assert result.tzinfo is UTC


@pytest.mark.parametrize(
    "dialect", DIALECTS, ids=lambda item: item.name
)
@pytest.mark.parametrize("value", INVALID_TIMESTAMPS)
def test_invalid_database_bind_rejected(dialect, value):
    with pytest.raises(ValueError):
        UTCDateTime().process_bind_param(
            value, dialect
        )


@pytest.mark.parametrize(
    "dialect", DIALECTS, ids=lambda item: item.name
)
@pytest.mark.parametrize("value", INVALID_TIMESTAMPS)
def test_invalid_database_result_rejected(dialect, value):
    with pytest.raises(ValueError):
        UTCDateTime().process_result_value(
            value, dialect
        )


@pytest.mark.parametrize(
    "dialect", DIALECTS, ids=lambda item: item.name
)
def test_naive_database_bind_rejected(dialect):
    with pytest.raises(ValueError, match="timezone-aware"):
        UTCDateTime().process_bind_param(
            TIMESTAMP.replace(tzinfo=None),
            dialect,
        )


@pytest.mark.parametrize("microsecond", (0, 1, 123456, 999999))
def test_sqlite_naive_result_restores_utc(microsecond):
    expected = TIMESTAMP.replace(
        microsecond=microsecond,
    )

    result = UTCDateTime().process_result_value(
        expected.replace(tzinfo=None),
        sqlite.dialect(),
    )

    assert result == expected
    assert result.tzinfo is UTC


def test_postgresql_naive_result_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        UTCDateTime().process_result_value(
            TIMESTAMP.replace(tzinfo=None),
            postgresql.dialect(),
        )


@pytest.mark.parametrize(
    "dialect", DIALECTS, ids=lambda item: item.name
)
def test_null_timestamp_preserved(dialect):
    datatype = UTCDateTime()

    assert datatype.process_bind_param(
        None, dialect
    ) is None

    assert datatype.process_result_value(
        None, dialect
    ) is None


@pytest.mark.parametrize(
    "dialect", DIALECTS, ids=lambda item: item.name
)
def test_database_dst_fold_preserved(dialect):
    eastern = ZoneInfo("America/New_York")

    first = datetime(
        2026, 11, 1, 1, 30,
        tzinfo=eastern,
        fold=0,
    )

    second = first.replace(fold=1)

    datatype = UTCDateTime()

    first_stored = datatype.process_bind_param(
        first, dialect
    )

    second_stored = datatype.process_bind_param(
        second, dialect
    )

    first_result = datatype.process_result_value(
        first_stored, dialect
    )

    second_result = datatype.process_result_value(
        second_stored, dialect
    )

    assert first_result.tzinfo is UTC
    assert second_result.tzinfo is UTC

    assert second_result - first_result == (
        timedelta(hours=1)
    )


@pytest.fixture
def timestamp_database():
    engine = create_engine("sqlite://")

    metadata = MetaData()

    table = Table(
        "timestamp_regression",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("timestamp", UTCDateTime(), nullable=True),
    )

    metadata.create_all(engine)

    try:
        yield engine, table
    finally:
        engine.dispose()


@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("microsecond", (0, 1, 123456, 999999))
def test_sqlite_actual_database_round_trip(
    timestamp_database, zone, microsecond
):
    engine, table = timestamp_database

    expected = TIMESTAMP.replace(
        microsecond=microsecond,
    )

    with engine.begin() as connection:
        connection.execute(
            insert(table).values(
                id=1,
                timestamp=expected.astimezone(zone),
            )
        )

        raw = connection.exec_driver_sql(
            "SELECT timestamp FROM timestamp_regression"
        ).scalar_one()

        assert datetime.fromisoformat(raw) == (
            expected.replace(tzinfo=None)
        )

        restored = connection.execute(
            select(table.c.timestamp)
        ).scalar_one()

        assert restored == expected
        assert restored.tzinfo is UTC


def test_sqlite_actual_database_dst_ordering(
    timestamp_database,
):
    engine, table = timestamp_database

    eastern = ZoneInfo("America/New_York")

    first = datetime(
        2026, 11, 1, 1, 30,
        tzinfo=eastern,
        fold=0,
    )

    second = first.replace(fold=1)

    with engine.begin() as connection:
        connection.execute(
            insert(table),
            [
                {"id": 1, "timestamp": second},
                {"id": 2, "timestamp": first},
            ],
        )

        rows = connection.execute(
            select(table.c.id, table.c.timestamp)
            .order_by(table.c.timestamp)
        ).all()

        assert [row.id for row in rows] == [2, 1]

        assert rows[1].timestamp - rows[0].timestamp == (
            timedelta(hours=1)
        )


def test_sqlite_actual_database_null_round_trip(
    timestamp_database,
):
    engine, table = timestamp_database

    with engine.begin() as connection:
        connection.execute(
            insert(table).values(
                id=1,
                timestamp=None,
            )
        )

        assert connection.execute(
            select(table.c.timestamp)
        ).scalar_one() is None


def test_sqlite_actual_database_microsecond_ordering(
    timestamp_database,
):
    engine, table = timestamp_database

    first = TIMESTAMP
    second = first + timedelta(microseconds=1)

    with engine.begin() as connection:
        connection.execute(
            insert(table),
            [
                {"id": 1, "timestamp": second},
                {"id": 2, "timestamp": first},
            ],
        )

        rows = connection.execute(
            select(table.c.id, table.c.timestamp)
            .order_by(table.c.timestamp)
        ).all()

        assert [row.id for row in rows] == [2, 1]

        assert rows[1].timestamp - rows[0].timestamp == (
            timedelta(microseconds=1)
        )
