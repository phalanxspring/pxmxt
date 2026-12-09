"""Canonical timestamp handling for monitoring domain models."""

from __future__ import annotations

from datetime import datetime, timezone


def normalize_utc_timestamp(
    value: datetime,
    *,
    field_name: str = "timestamp",
) -> datetime:
    """Validate an aware datetime and preserve its instant in UTC."""

    if not isinstance(value, datetime):
        raise ValueError(
            f"{field_name} must be a timezone-aware datetime"
        )

    if value.tzinfo is None:
        raise ValueError(
            f"{field_name} must be timezone-aware"
        )

    try:
        offset = value.utcoffset()

        if offset is None:
            raise ValueError("UTC offset is unavailable")

        normalized = value.astimezone(timezone.utc)

    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            f"{field_name} must have a valid UTC representation"
        ) from exc

    return normalized
