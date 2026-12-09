"""Scheduled US market sessions, independent of contract expiration rules."""
from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import Enum
from functools import lru_cache
from threading import Lock

import pandas_market_calendars as mcal

from app.market_time import exchange_date


class MarketCalendarError(RuntimeError):
    """A scheduled session could not be resolved reliably."""


class MarketCalendar(str, Enum):
    NYSE = "NYSE"
    CBOE_EQUITY_OPTIONS = "CBOE_Equity_Options"
    CBOE_INDEX_OPTIONS = "CBOE_Index_Options"


@dataclass(frozen=True)
class MarketSession:
    calendar: MarketCalendar
    session_date: date
    market_open: datetime
    market_close: datetime
    is_early_close: bool


# Access to mutable third-party calendar providers is serialized.
_provider_lock = Lock()


@lru_cache(maxsize=len(MarketCalendar))
def _get_provider(calendar: MarketCalendar):
    return mcal.get_calendar(calendar.value)


@lru_cache(maxsize=4096)
def _resolve(calendar: MarketCalendar, day: date) -> MarketSession | None:
    with _provider_lock:
        try:
            provider = _get_provider(calendar)
            schedule = provider.schedule(start_date=day, end_date=day, tz="UTC")
            if schedule.empty:
                return None
            if len(schedule) != 1 or schedule.index[0].date() != day:
                raise ValueError("Unexpected session index.")
            row = schedule.iloc[0]
            opening = row["market_open"].to_pydatetime()
            closing = row["market_close"].to_pydatetime()
            if opening.utcoffset() is None or closing.utcoffset() is None:
                raise ValueError("Session timestamps must be aware.")
            opening = opening.astimezone(timezone.utc)
            closing = closing.astimezone(timezone.utc)
            if not opening < closing or exchange_date(opening) != day or exchange_date(closing) != day:
                raise ValueError("Invalid session boundaries.")
            return MarketSession(calendar, day, opening, closing,
                                 not provider.early_closes(schedule).empty)
        except Exception as exc:
            _get_provider.cache_clear()
            raise MarketCalendarError(f"Unable to resolve {calendar.value} session for {day}.") from exc


def get_market_session(calendar: MarketCalendar, day: date) -> MarketSession | None:
    """Return a scheduled session, or None for a scheduled closed day."""
    if not isinstance(calendar, MarketCalendar):
        raise ValueError("Unsupported market calendar.")
    if type(day) is not date:
        raise ValueError("Session day must be a date.")
    return _resolve(calendar, day)


def is_trading_day(calendar: MarketCalendar, day: date) -> bool:
    return get_market_session(calendar, day) is not None


def is_market_open(calendar: MarketCalendar, timestamp: datetime) -> bool:
    """Check scheduled hours only, not live halts or contract eligibility."""
    if not isinstance(timestamp, datetime) or timestamp.utcoffset() is None:
        raise ValueError("Timestamp must include a timezone.")
    instant = timestamp.astimezone(timezone.utc)
    session = get_market_session(calendar, exchange_date(instant))
    return session is not None and session.market_open <= instant < session.market_close
