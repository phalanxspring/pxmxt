from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from app.data.providers import (
    SchwabDataError,
    SchwabMarketDataProvider,
)


QUOTE_TIMESTAMP = 1796681004129
LEGACY_TIMESTAMP = 1796680000000

EXPECTED_TIMESTAMP = datetime.fromtimestamp(
    QUOTE_TIMESTAMP / 1000,
    tz=timezone.utc,
)


def make_provider(timestamp_fields):
    """Construct a provider using the observed Schwab equity schema."""

    quote = {
        "bidPrice": 720.62,
        "askPrice": 720.85,
        "lastPrice": 720.70,
        **timestamp_fields,
    }

    payload = {
        "SPY": {
            "assetMainType": "EQUITY",
            "assetSubType": "ETF",
            "quoteType": "NBBO",
            "realtime": True,
            "symbol": "SPY",
            "quote": quote,
        }
    }

    response = Mock()
    response.json.return_value = payload

    client = Mock()
    client.get_quote.return_value = response

    return SchwabMarketDataProvider(client), client


def test_live_equity_quote_schema():
    provider, client = make_provider(
        {"quoteTime": QUOTE_TIMESTAMP}
    )

    quote = provider.get_underlying_quote("spy")

    assert quote.symbol == "SPY"
    assert quote.bid == pytest.approx(720.62)
    assert quote.ask == pytest.approx(720.85)
    assert quote.last == pytest.approx(720.70)
    assert quote.source == "schwab"
    assert quote.quote_timestamp == EXPECTED_TIMESTAMP
    assert quote.quote_timestamp.tzinfo == timezone.utc

    client.get_quote.assert_called_once_with("SPY")


def test_equity_quote_prefers_current_timestamp_field():
    provider, _ = make_provider(
        {
            "quoteTime": QUOTE_TIMESTAMP,
            "quoteTimeInLong": LEGACY_TIMESTAMP,
        }
    )

    quote = provider.get_underlying_quote("SPY")

    assert quote.quote_timestamp == EXPECTED_TIMESTAMP


def test_equity_quote_supports_legacy_timestamp():
    provider, _ = make_provider(
        {"quoteTimeInLong": LEGACY_TIMESTAMP}
    )

    quote = provider.get_underlying_quote("SPY")

    assert quote.quote_timestamp == datetime.fromtimestamp(
        LEGACY_TIMESTAMP / 1000,
        tz=timezone.utc,
    )


def test_equity_quote_null_current_timestamp_uses_legacy():
    provider, _ = make_provider(
        {
            "quoteTime": None,
            "quoteTimeInLong": LEGACY_TIMESTAMP,
        }
    )

    quote = provider.get_underlying_quote("SPY")

    assert quote.quote_timestamp == datetime.fromtimestamp(
        LEGACY_TIMESTAMP / 1000,
        tz=timezone.utc,
    )


@pytest.mark.parametrize(
    "timestamp_fields",
    [
        {},
        {"quoteTime": None},
        {"quoteTimeInLong": None},
        {
            "quoteTime": None,
            "quoteTimeInLong": None,
        },
    ],
)
def test_equity_quote_rejects_missing_timestamps(
    timestamp_fields,
):
    provider, _ = make_provider(timestamp_fields)

    with pytest.raises(SchwabDataError, match="timestamp"):
        provider.get_underlying_quote("SPY")


@pytest.mark.parametrize(
    "invalid_timestamp",
    [
        "not-a-timestamp",
        float("nan"),
        float("inf"),
        float("-inf"),
    ],
)
def test_equity_quote_rejects_invalid_current_timestamp(
    invalid_timestamp,
):
    provider, _ = make_provider(
        {"quoteTime": invalid_timestamp}
    )

    with pytest.raises(SchwabDataError, match="timestamp"):
        provider.get_underlying_quote("SPY")


def test_invalid_current_timestamp_does_not_use_legacy():
    provider, _ = make_provider(
        {
            "quoteTime": "invalid",
            "quoteTimeInLong": LEGACY_TIMESTAMP,
        }
    )

    with pytest.raises(SchwabDataError, match="timestamp"):
        provider.get_underlying_quote("SPY")


def test_equity_quote_does_not_use_trade_timestamp():
    provider, _ = make_provider(
        {"tradeTime": QUOTE_TIMESTAMP}
    )

    with pytest.raises(SchwabDataError, match="timestamp"):
        provider.get_underlying_quote("SPY")
