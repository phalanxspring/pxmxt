"""Calendar dates for supported US equity instruments."""
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

EXCHANGE_TIMEZONE = ZoneInfo("America/New_York")


def exchange_date(timestamp: datetime | None = None) -> date:
    """Return the New York calendar date of an aware instant."""
    if timestamp is None:
        timestamp = datetime.now(timezone.utc)
    if not isinstance(timestamp, datetime) or timestamp.utcoffset() is None:
        raise ValueError("Timestamp must include a timezone.")
    return timestamp.astimezone(EXCHANGE_TIMEZONE).date()
