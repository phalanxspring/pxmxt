from dataclasses import FrozenInstanceError
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app import market_calendar as mc


@pytest.mark.parametrize("calendar", list(mc.MarketCalendar))
@pytest.mark.parametrize("day", [date(2026, 11, 26), date(2026, 12, 25), date(2026, 12, 12)])
def test_closed_days(calendar, day):
    assert mc.get_market_session(calendar, day) is None
    assert not mc.is_trading_day(calendar, day)


@pytest.mark.parametrize("calendar", list(mc.MarketCalendar))
@pytest.mark.parametrize("day, hour, early", [(date(2026, 12, 8), 16, False), (date(2026, 11, 27), 13, True), (date(2026, 12, 24), 13, True)])
def test_session(calendar, day, hour, early):
    session = mc.get_market_session(calendar, day)
    zone = ZoneInfo("America/New_York")
    minute = 15 if calendar is mc.MarketCalendar.CBOE_INDEX_OPTIONS else 0
    assert session.market_open == datetime(day.year, day.month, day.day, 9, 30, tzinfo=zone)
    assert session.market_close == datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
    assert session.market_open.tzinfo is timezone.utc
    assert session.market_close.tzinfo is timezone.utc
    assert session.is_early_close is early
    assert mc.is_trading_day(calendar, day)
    assert mc.get_market_session(calendar, day) is session
    with pytest.raises(FrozenInstanceError):
        session.is_early_close = not early
    for zone in (timezone.utc, ZoneInfo("Pacific/Honolulu"), zone):
        assert not mc.is_market_open(calendar, (session.market_open - timedelta(microseconds=1)).astimezone(zone))
        assert mc.is_market_open(calendar, session.market_open.astimezone(zone))
        assert mc.is_market_open(calendar, (session.market_close - timedelta(microseconds=1)).astimezone(zone))
        assert not mc.is_market_open(calendar, session.market_close.astimezone(zone))


@pytest.mark.parametrize("calendar", list(mc.MarketCalendar))
@pytest.mark.parametrize("day, hour", [(date(2026, 3, 6), 14), (date(2026, 3, 9), 13), (date(2026, 10, 30), 13), (date(2026, 11, 2), 14)])
def test_dst(calendar, day, hour):
    session = mc.get_market_session(calendar, day)
    assert session.market_open.hour == hour
    assert session.market_open.minute == 30


@pytest.mark.parametrize("day", [None, "2026-12-08", datetime(2026, 12, 8)])
def test_invalid_day(day):
    with pytest.raises(ValueError):
        mc.get_market_session(mc.MarketCalendar.NYSE, day)


def test_invalid_calendar():
    with pytest.raises(ValueError):
        mc.get_market_session("NYSE", date(2026, 12, 8))


@pytest.mark.parametrize("stamp", [None, datetime(2026, 12, 8)])
def test_invalid_timestamp(stamp):
    with pytest.raises(ValueError):
        mc.is_market_open(mc.MarketCalendar.NYSE, stamp)


def test_failure_not_cached(monkeypatch):
    mc._resolve.cache_clear()
    mc._get_provider.cache_clear()
    original = mc.mcal.get_calendar
    def fail(name):
        raise RuntimeError("simulated failure")
    day = date(2026, 12, 8)
    with monkeypatch.context() as patch:
        patch.setattr(mc.mcal, "get_calendar", fail)
        with pytest.raises(mc.MarketCalendarError):
            mc.get_market_session(mc.MarketCalendar.NYSE, day)
    assert mc.mcal.get_calendar is original
    assert mc.get_market_session(mc.MarketCalendar.NYSE, day) is not None


def test_closed_timestamp():
    assert not mc.is_market_open(mc.MarketCalendar.NYSE, datetime(2026, 12, 25, 16, tzinfo=timezone.utc))


@pytest.fixture
def empty_calendar_caches():
    mc._resolve.cache_clear()
    mc._get_provider.cache_clear()
    yield
    mc._resolve.cache_clear()
    mc._get_provider.cache_clear()


def test_provider_reused_across_dates(monkeypatch, empty_calendar_caches):
    original = mc.mcal.get_calendar
    calls = []
    def counted(name):
        calls.append(name)
        return original(name)
    monkeypatch.setattr(mc.mcal, "get_calendar", counted)
    for calendar in mc.MarketCalendar:
        for day in (date(2026, 12, 17), date(2026, 12, 18), date(2026, 12, 25)):
            mc.get_market_session(calendar, day)
    assert calls == [calendar.value for calendar in mc.MarketCalendar]
    assert mc._get_provider.cache_info().currsize == 3


def test_concurrent_provider_access(monkeypatch, empty_calendar_caches):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Lock
    from time import sleep

    original = mc.mcal.get_calendar
    guard = Lock()
    calls = []
    class GuardedProvider:
        def __init__(self, provider):
            self.provider = provider
        def schedule(self, **kwargs):
            assert guard.acquire(blocking=False), "Concurrent provider access"
            try:
                sleep(0.01)
                return self.provider.schedule(**kwargs)
            finally:
                guard.release()
        def early_closes(self, schedule):
            assert guard.acquire(blocking=False), "Concurrent provider access"
            try:
                return self.provider.early_closes(schedule)
            finally:
                guard.release()
    def factory(name):
        calls.append(name)
        return GuardedProvider(original(name))
    monkeypatch.setattr(mc.mcal, "get_calendar", factory)
    days = [date(2026, 12, 17) + timedelta(days=i) for i in range(12)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        sessions = list(pool.map(lambda day: mc.get_market_session(mc.MarketCalendar.NYSE, day), days))
    assert calls == ["NYSE"]
    assert sum(session is not None for session in sessions) == 7
    assert sessions[7].is_early_close
    assert sessions[8] is None


def test_failed_provider_discarded(monkeypatch, empty_calendar_caches):
    original = mc.mcal.get_calendar
    class BrokenProvider:
        def schedule(self, **kwargs):
            raise RuntimeError("schedule failure")
    monkeypatch.setattr(mc.mcal, "get_calendar", lambda name: BrokenProvider())
    day = date(2026, 12, 17)
    with pytest.raises(mc.MarketCalendarError):
        mc.get_market_session(mc.MarketCalendar.NYSE, day)
    assert mc._get_provider.cache_info().currsize == 0
    monkeypatch.setattr(mc.mcal, "get_calendar", original)
    assert mc.get_market_session(mc.MarketCalendar.NYSE, day) is not None
