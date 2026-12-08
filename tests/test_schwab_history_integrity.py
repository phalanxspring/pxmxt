"""Historical Schwab response integrity regression tests."""

from datetime import date, datetime, timezone
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from app.data.providers.schwab import (
    SchwabDataError,
    SchwabMarketDataProvider,
)


MARKET_TIMEZONE = ZoneInfo("America/New_York")

START_DATE = date(2026, 11, 30)
END_DATE = date(2026, 12, 7)

MISSING = object()


def make_candle(
    day=date(2026, 12, 1),
    *,
    hour=6,
    minute=0,
):
    timestamp = datetime(
        day.year,
        day.month,
        day.day,
        hour,
        minute,
        tzinfo=timezone.utc,
    )

    return {
        "datetime": int(timestamp.timestamp() * 1000),
        "open": 730.0,
        "high": 735.0,
        "low": 720.0,
        "close": 725.0,
        "volume": 100000,
    }


def make_payload(
    *,
    symbol="SPY",
    empty=False,
    candles=None,
):
    if candles is None:
        candles = [make_candle()]

    payload = {
        "candles": candles,
    }

    if symbol is not MISSING:
        payload["symbol"] = symbol

    if empty is not MISSING:
        payload["empty"] = empty

    return payload


def retrieve(
    payload,
    *,
    symbol="SPY",
    start_date=START_DATE,
    end_date=END_DATE,
):
    client = Mock()

    client.get_price_history_every_day.return_value \
        .json.return_value = payload

    provider = SchwabMarketDataProvider(client)

    return provider.get_historical_prices(
        symbol,
        start_date=start_date,
        end_date=end_date,
    )


# ============================================================
# Response identity
# ============================================================


@pytest.mark.parametrize(
    "symbol",
    [
        MISSING,
        None,
        "",
        " ",
        "QQQ",
        "SPY2",
        123,
        True,
        [],
        {},
    ],
)
def test_history_rejects_invalid_response_symbol(symbol):
    payload = make_payload(symbol=symbol)

    with pytest.raises(SchwabDataError):
        retrieve(payload)


@pytest.mark.parametrize(
    "symbol",
    [
        "SPY",
        "spy",
        " Spy ",
    ],
)
def test_history_accepts_matching_response_symbol(symbol):
    payload = make_payload(symbol=symbol)

    bars = retrieve(payload)

    assert len(bars) == 1


def test_history_normalizes_requested_symbol():
    bars = retrieve(
        make_payload(),
        symbol=" spy ",
    )

    assert len(bars) == 1


def test_empty_history_still_requires_matching_symbol():
    payload = make_payload(
        symbol="QQQ",
        empty=True,
        candles=[],
    )

    with pytest.raises(SchwabDataError):
        retrieve(payload)


# ============================================================
# Empty response consistency
# ============================================================


@pytest.mark.parametrize(
    "empty",
    [
        MISSING,
        None,
        0,
        1,
        "true",
        "false",
        [],
        {},
    ],
)
def test_history_rejects_invalid_empty_status(empty):
    payload = make_payload(empty=empty)

    with pytest.raises(SchwabDataError):
        retrieve(payload)


def test_history_accepts_explicit_empty_response():
    payload = make_payload(
        empty=True,
        candles=[],
    )

    assert retrieve(payload) == []


def test_history_accepts_nonempty_response():
    bars = retrieve(
        make_payload(empty=False)
    )

    assert len(bars) == 1


def test_history_rejects_empty_flag_with_candles():
    payload = make_payload(
        empty=True,
        candles=[make_candle()],
    )

    with pytest.raises(SchwabDataError):
        retrieve(payload)


def test_history_rejects_nonempty_flag_without_candles():
    payload = make_payload(
        empty=False,
        candles=[],
    )

    with pytest.raises(SchwabDataError):
        retrieve(payload)


# ============================================================
# Trading-date boundaries
# ============================================================


@pytest.mark.parametrize(
    "day",
    [
        date(2026, 11, 29),
        date(2026, 12, 8),
    ],
)
def test_history_rejects_out_of_range_trading_date(day):
    payload = make_payload(
        candles=[make_candle(day)],
    )

    with pytest.raises(SchwabDataError):
        retrieve(payload)


@pytest.mark.parametrize(
    "day",
    [
        START_DATE,
        END_DATE,
    ],
)
def test_history_accepts_inclusive_date_boundaries(day):
    payload = make_payload(
        candles=[make_candle(day)],
    )

    bars = retrieve(payload)

    assert len(bars) == 1

    assert bars[0].timestamp.astimezone(
        MARKET_TIMEZONE
    ).date() == day


def test_history_uses_market_date_not_utc_date():
    payload = make_payload(
        candles=[
            make_candle(
                date(2026, 11, 30),
                hour=4,
                minute=59,
            ),
        ],
    )

    # November 30 UTC is still November 29 in New York.

    with pytest.raises(SchwabDataError):
        retrieve(payload)


def test_history_accepts_next_utc_date_within_market_range():
    payload = make_payload(
        candles=[
            make_candle(
                date(2026, 12, 8),
                hour=4,
                minute=59,
            ),
        ],
    )

    bars = retrieve(payload)

    assert len(bars) == 1

    assert bars[0].timestamp.astimezone(
        MARKET_TIMEZONE
    ).date() == END_DATE


def test_history_preserves_observed_timestamp_variations():
    payload = make_payload(
        candles=[
            make_candle(
                date(2026, 12, 4),
                hour=6,
            ),
            make_candle(
                date(2026, 12, 7),
                hour=5,
            ),
        ],
    )

    bars = retrieve(payload)

    assert len(bars) == 2

    assert bars[0].timestamp.hour == 6
    assert bars[1].timestamp.hour == 5


def test_history_rejects_entire_response_with_invalid_date():
    payload = make_payload(
        candles=[
            make_candle(date(2026, 12, 1)),
            make_candle(date(2026, 12, 8)),
        ],
    )

    with pytest.raises(SchwabDataError):
        retrieve(payload)


# ============================================================
# Duplicate trading dates
# ============================================================


def test_history_rejects_duplicate_timestamps():
    candle = make_candle()

    payload = make_payload(
        candles=[candle, candle.copy()],
    )

    with pytest.raises(SchwabDataError):
        retrieve(payload)


def test_history_rejects_duplicate_market_dates():
    payload = make_payload(
        candles=[
            make_candle(hour=5),
            make_candle(hour=6),
        ],
    )

    with pytest.raises(SchwabDataError):
        retrieve(payload)


def test_history_rejects_duplicate_dates_across_utc_boundary():
    payload = make_payload(
        candles=[
            make_candle(
                date(2026, 12, 1),
                hour=6,
            ),
            make_candle(
                date(2026, 12, 2),
                hour=2,
            ),
        ],
    )

    with pytest.raises(SchwabDataError):
        retrieve(payload)


def test_history_sorts_unique_market_dates():
    payload = make_payload(
        candles=[
            make_candle(date(2026, 12, 7)),
            make_candle(date(2026, 12, 1)),
            make_candle(date(2026, 12, 4)),
        ],
    )

    bars = retrieve(payload)

    assert [
        bar.timestamp.astimezone(
            MARKET_TIMEZONE
        ).date()
        for bar in bars
    ] == [
        date(2026, 12, 1),
        date(2026, 12, 4),
        date(2026, 12, 7),
    ]


def test_history_rejects_nonadjacent_duplicate_dates():
    payload = make_payload(
        candles=[
            make_candle(date(2026, 12, 1), hour=5),
            make_candle(date(2026, 12, 4)),
            make_candle(date(2026, 12, 1), hour=6),
        ],
    )

    with pytest.raises(SchwabDataError):
        retrieve(payload)
