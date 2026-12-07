from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.data.market import HistoricalPriceBar, UnderlyingQuote


def test_underlying_quote_normalizes_symbol():
    quote = UnderlyingQuote(
        symbol=" spy ",
        bid=600.00,
        ask=600.10,
        last=600.05,
        quote_timestamp=datetime.now(timezone.utc),
        source="test",
    )

    assert quote.symbol == "SPY"


def test_underlying_quote_rejects_crossed_market():
    with pytest.raises(ValidationError):
        UnderlyingQuote(
            symbol="SPY",
            bid=600.10,
            ask=600.00,
            quote_timestamp=datetime.now(timezone.utc),
        )


def test_underlying_quote_rejects_naive_timestamp():
    with pytest.raises(ValidationError):
        UnderlyingQuote(
            symbol="SPY",
            bid=600.00,
            ask=600.10,
            quote_timestamp=datetime(2026, 12, 6, 12, 0),
        )


def test_historical_bar_accepts_valid_ohlcv():
    bar = HistoricalPriceBar(
        timestamp=datetime.now(timezone.utc),
        open=100,
        high=105,
        low=99,
        close=103,
        volume=100000,
    )

    assert bar.high == 105
    assert bar.volume == 100000


@pytest.mark.parametrize(
    ("high", "low"),
    [
        (99, 98),
        (105, 106),
    ],
)
def test_historical_bar_rejects_invalid_price_range(high, low):
    with pytest.raises(ValidationError):
        HistoricalPriceBar(
            timestamp=datetime.now(timezone.utc),
            open=100,
            high=high,
            low=low,
            close=103,
            volume=100000,
        )


def test_historical_bar_rejects_negative_volume():
    with pytest.raises(ValidationError):
        HistoricalPriceBar(
            timestamp=datetime.now(timezone.utc),
            open=100,
            high=105,
            low=99,
            close=103,
            volume=-1,
        )
