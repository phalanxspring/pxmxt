"""Regression tests for Schwab historical SDK compatibility."""

from datetime import date, datetime, time, timezone
from unittest.mock import create_autospec
from zoneinfo import ZoneInfo

import pytest

from schwab.client import Client

from app.data.providers.schwab import (
    SchwabMarketDataProvider,
)


MARKET_TIMEZONE = ZoneInfo("America/New_York")


@pytest.fixture
def sdk_client():
    client = create_autospec(
        Client,
        instance=True,
        spec_set=True,
    )

    response = (
        client.get_price_history_every_day.return_value
    )

    response.json.return_value = {
        "symbol": "SPY",
        "empty": True,
        "candles": [],
    }

    return client


@pytest.fixture
def provider(sdk_client):
    return SchwabMarketDataProvider(sdk_client)


def test_history_uses_installed_sdk_signature(
    provider,
    sdk_client,
):
    bars = provider.get_historical_prices(
        "SPY",
        start_date=date(2026, 11, 30),
        end_date=date(2026, 12, 7),
    )

    assert bars == []

    sdk_client.get_price_history_every_day.assert_called_once_with(
        "SPY",
        start_datetime=datetime(
            2026, 11, 30,
            tzinfo=MARKET_TIMEZONE,
        ),
        end_datetime=datetime.combine(
            date(2026, 12, 7),
            time.max,
            tzinfo=MARKET_TIMEZONE,
        ),
        need_extended_hours_data=False,
    )


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (
            date(2026, 12, 1),
            date(2026, 12, 7),
        ),
        (
            date(2026, 7, 1),
            date(2026, 7, 7),
        ),
        (
            date(2026, 3, 6),
            date(2026, 3, 10),
        ),
        (
            date(2026, 10, 30),
            date(2026, 11, 3),
        ),
        (
            date(2026, 12, 7),
            date(2026, 12, 7),
        ),
    ],
)
def test_history_preserves_market_calendar_boundaries(
    provider,
    sdk_client,
    start,
    end,
):
    provider.get_historical_prices(
        "spy",
        start_date=start,
        end_date=end,
    )

    args, kwargs = (
        sdk_client.get_price_history_every_day.call_args
    )

    assert args == ("SPY",)

    start_datetime = kwargs["start_datetime"]
    end_datetime = kwargs["end_datetime"]

    assert start_datetime.date() == start
    assert end_datetime.date() == end

    assert start_datetime.time() == time.min
    assert end_datetime.time() == time.max

    assert start_datetime.tzinfo == MARKET_TIMEZONE
    assert end_datetime.tzinfo == MARKET_TIMEZONE

    assert start_datetime.utcoffset() is not None
    assert end_datetime.utcoffset() is not None

    assert (
        start_datetime.astimezone(timezone.utc)
        < end_datetime.astimezone(timezone.utc)
    )

    assert kwargs["need_extended_hours_data"] is False

    assert "start_date" not in kwargs
    assert "end_date" not in kwargs


@pytest.mark.parametrize(
    ("day", "expected_utc_hour"),
    [
        (date(2026, 1, 15), 5),
        (date(2026, 7, 15), 4),
    ],
)
def test_history_respects_daylight_saving_time(
    provider,
    sdk_client,
    day,
    expected_utc_hour,
):
    provider.get_historical_prices(
        "SPY",
        start_date=day,
        end_date=day,
    )

    kwargs = (
        sdk_client.get_price_history_every_day
        .call_args.kwargs
    )

    utc_start = kwargs[
        "start_datetime"
    ].astimezone(timezone.utc)

    assert utc_start.hour == expected_utc_hour


def test_reversed_history_range_never_invokes_sdk(
    provider,
    sdk_client,
):
    with pytest.raises(ValueError):
        provider.get_historical_prices(
            "SPY",
            start_date=date(2026, 12, 7),
            end_date=date(2026, 12, 1),
        )

    sdk_client.get_price_history_every_day.assert_not_called()


def test_history_preserves_actual_candle_timestamps(
    provider,
    sdk_client,
):
    timestamps = [
        datetime(
            2026, 12, 4, 6,
            tzinfo=timezone.utc,
        ),
        datetime(
            2026, 12, 7, 5,
            tzinfo=timezone.utc,
        ),
    ]

    response = (
        sdk_client.get_price_history_every_day.return_value
    )

    response.json.return_value = {
        "symbol": "SPY",
        "empty": False,
        "candles": [
            {
                "datetime": int(
                    timestamp.timestamp() * 1000
                ),
                "open": 730.0,
                "high": 735.0,
                "low": 720.0,
                "close": 725.0,
                "volume": 100000,
            }
            for timestamp in reversed(timestamps)
        ],
    }

    bars = provider.get_historical_prices(
        "SPY",
        start_date=date(2026, 12, 4),
        end_date=date(2026, 12, 7),
    )

    assert [
        bar.timestamp for bar in bars
    ] == timestamps

    assert all(
        bar.timestamp.utcoffset().total_seconds() == 0
        for bar in bars
    )
