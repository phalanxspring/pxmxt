from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator

from app.monitoring.time import normalize_utc_timestamp


class UTCDateTime(TypeDecorator[datetime]):
    """Store timezone-aware timestamps consistently in UTC.

    SQLite stores naive UTC values and restores UTC on retrieval.
    Other dialects must return timezone-aware datetime values.
    """

    impl = DateTime
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect):
        return dialect.type_descriptor(DateTime(timezone=True))

    def process_bind_param(
        self,
        value: datetime | None,
        dialect: Dialect,
    ) -> datetime | None:
        if value is None:
            return None

        value = normalize_utc_timestamp(
            value,
            field_name="Database timestamps",
        )

        # SQLite does not preserve timezone information in DateTime columns.
        if dialect.name == "sqlite":
            return value.replace(tzinfo=None)

        return value

    def process_result_value(
        self,
        value: datetime | None,
        dialect: Dialect,
    ) -> datetime | None:
        if value is None:
            return None

        if not isinstance(value, datetime):
            raise ValueError(
                "Database result must be a datetime"
            )

        # SQLite stores normalized UTC timestamps without
        # timezone metadata. Only genuinely naive SQLite
        # values may have UTC restored automatically.
        if value.tzinfo is None and dialect.name == "sqlite":
            return value.replace(tzinfo=timezone.utc)

        return normalize_utc_timestamp(
            value,
            field_name="Database result timestamp",
        )
