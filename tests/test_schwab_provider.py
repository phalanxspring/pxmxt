
from datetime import date, datetime, timezone

import pytest

from app.data.providers import (
    SchwabDataError,
    SchwabMarketDataProvider,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeSchwabClient:
    def __init__(self):
        self.quote_response = None
        self.chain_response = None
        self.history_response = None
        self.calls = []

    def get_quote(self, symbol):
        self.calls.append(("quote", symbol))
        return self.quote_response

    def get_option_chain(self, symbol, **kwargs):
        self.calls.append(("chain", symbol, kwargs))
        return self.chain_response

    def get_price_history_every_day(
        self,
        symbol,
        *,
        start_datetime=None,
        end_datetime=None,
        need_extended_hours_data=None,
        need_previous_close=None,
    ):
        self.calls.append(
            (
                "history",
                symbol,
                {
                    "start_datetime": start_datetime,
                    "end_datetime": end_datetime,
                    "need_extended_hours_data": (
                        need_extended_hours_data
                    ),
                    "need_previous_close": need_previous_close,
                },
            )
        )

        return self.history_response


@pytest.fixture
def client():
    return FakeSchwabClient()


@pytest.fixture
def provider(client):
    return SchwabMarketDataProvider(client)


def test_underlying_quote_normalization(client, provider):
    client.quote_response = FakeResponse(
        {
            "SPY": {
                "symbol": "SPY",
                "quote": {
                    "bidPrice": 600.00,
                    "askPrice": 600.10,
                    "lastPrice": 600.05,
                    "quoteTimeInLong": 1796572800000,
                }
            }
        }
    )

    quote = provider.get_underlying_quote("spy")

    assert quote.symbol == "SPY"
    assert quote.bid == 600.00
    assert quote.ask == 600.10
    assert quote.last == 600.05
    assert quote.source == "schwab"


def test_underlying_quote_rejects_missing_timestamp(client, provider):
    client.quote_response = FakeResponse(
        {
            "SPY": {
                "symbol": "SPY",
                "quote": {
                    "bidPrice": 600.00,
                    "askPrice": 600.10,
                }
            }
        }
    )

    with pytest.raises(SchwabDataError, match="timestamp"):
        provider.get_underlying_quote("SPY")


def test_underlying_quote_rejects_missing_symbol(client, provider):
    client.quote_response = FakeResponse({})

    with pytest.raises(SchwabDataError):
        provider.get_underlying_quote("SPY")


def test_option_chain_normalization(client, provider):
    timestamp = 1796572800000

    client.chain_response = FakeResponse(
        {
            "symbol": "SPY",
            "status": "SUCCESS",
            "underlyingPrice": 600.0,
            "callExpDateMap": {
                "2027-01-15:40": {
                    "600.0": [
                        {
                            "symbol": "SPY   270115C00600000",
                            "strikePrice": 600.0,
                            "expirationDate": "2027-01-15T21:00:00.000+00:00",
                            "multiplier": 100.0,
                            "bid": 5.0,
                            "ask": 5.2,
                            "last": 5.1,
                            "bidSize": 20,
                            "askSize": 25,
                            "totalVolume": 1200,
                            "openInterest": 8500,
                            "volatility": 25.0,
                            "quoteTimeInLong": timestamp,
                        }
                    ]
                }
            },
            "putExpDateMap": {
                "2027-01-15:40": {
                    "600.0": [
                        {
                            "symbol": "SPY   270115P00600000",
                            "strikePrice": 600.0,
                            "expirationDate": "2027-01-15T21:00:00.000+00:00",
                            "multiplier": 100.0,
                            "bid": 4.8,
                            "ask": 5.0,
                            "last": 4.9,
                            "bidSize": 15,
                            "askSize": 20,
                            "totalVolume": 900,
                            "openInterest": 7000,
                            "volatility": 30.0,
                            "quoteTimeInLong": timestamp,
                        }
                    ]
                }
            },
        }
    )

    chain = provider.get_option_chain("spy")

    assert chain.underlying_symbol == "SPY"
    assert chain.underlying_price == 600.0
    assert len(chain.contracts) == 2

    call = next(
        quote for quote in chain.contracts
        if quote.contract.option_type == "call"
    )

    put = next(
        quote for quote in chain.contracts
        if quote.contract.option_type == "put"
    )

    assert call.implied_volatility == pytest.approx(0.25)
    assert put.implied_volatility == pytest.approx(0.30)
    assert call.volume == 1200
    assert call.open_interest == 8500
    assert call.source == "schwab"


def test_option_chain_preserves_unknown_liquidity(client, provider):
    client.chain_response = FakeResponse(
        {
            "symbol": "SPY",
            "status": "SUCCESS",
            "underlyingPrice": 600.0,
            "callExpDateMap": {
                "2027-01-15:40": {
                    "600.0": [
                        {
                            "symbol": "SPY   270115C00600000",
                            "strikePrice": 600.0,
                            "expirationDate": "2027-01-15T21:00:00+00:00",
                            "multiplier": 100.0,
                            "bid": 5.0,
                            "ask": 5.2,
                            "quoteTimeInLong": 1796572800000,
                        }
                    ]
                }
            },
            "putExpDateMap": {},
        }
    )

    chain = provider.get_option_chain("SPY")

    assert len(chain.contracts) == 1
    assert chain.contracts[0].volume is None
    assert chain.contracts[0].open_interest is None


def test_option_chain_filters_requested_option_type(client, provider):
    client.chain_response = FakeResponse(
        {
            "symbol": "SPY",
            "status": "SUCCESS",
            "underlyingPrice": 600.0,
            "callExpDateMap": {},
            "putExpDateMap": {},
        }
    )

    provider.get_option_chain(
        "SPY",
        option_type="put",
        strike_count=10,
    )

    _, _, kwargs = client.calls[-1]

    assert kwargs["contract_type"] == "PUT"
    assert kwargs["strike_count"] == 10


def test_option_chain_rejects_missing_underlying_price(client, provider):
    client.chain_response = FakeResponse(
        {
            "symbol": "SPY",
            "status": "SUCCESS",
            "callExpDateMap": {},
            "putExpDateMap": {},
        }
    )

    with pytest.raises(SchwabDataError, match="underlyingPrice"):
        provider.get_option_chain("SPY")


def test_option_chain_rejects_missing_contract_timestamp(client, provider):
    client.chain_response = FakeResponse(
        {
            "symbol": "SPY",
            "status": "SUCCESS",
            "underlyingPrice": 600.0,
            "callExpDateMap": {
                "2027-01-15:40": {
                    "600.0": [
                        {
                            "symbol": "SPY   270115C00600000",
                            "strikePrice": 600.0,
                            "expirationDate": "2027-01-15T21:00:00+00:00",
                            "multiplier": 100.0,
                            "bid": 5.0,
                            "ask": 5.2,
                        }
                    ]
                }
            },
            "putExpDateMap": {},
        }
    )

    with pytest.raises(SchwabDataError, match="timestamp"):
        provider.get_option_chain("SPY")


def test_option_chain_rejects_invalid_date_range(provider):
    with pytest.raises(ValueError):
        provider.get_option_chain(
            "SPY",
            from_date=date(2027, 2, 1),
            to_date=date(2027, 1, 1),
        )


def test_historical_prices_normalization(client, provider):
    client.history_response = FakeResponse(
        {
            "symbol": "SPY",
            "empty": False,
            "candles": [
                {
                    "datetime": 1796572800000,
                    "open": 600.0,
                    "high": 605.0,
                    "low": 598.0,
                    "close": 603.0,
                    "volume": 100000,
                },
                {
                    "datetime": 1796486400000,
                    "open": 595.0,
                    "high": 602.0,
                    "low": 594.0,
                    "close": 600.0,
                    "volume": 120000,
                },
            ]
        }
    )

    bars = provider.get_historical_prices(
        "SPY",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 6),
    )

    assert len(bars) == 2
    assert bars[0].timestamp < bars[1].timestamp
    assert bars[1].close == 603.0
    assert bars[1].volume == 100000
    _, _, kwargs = client.calls[-1]

    from datetime import datetime, time
    from zoneinfo import ZoneInfo

    market_timezone = ZoneInfo("America/New_York")

    assert kwargs["start_datetime"] == datetime.combine(
        date(2026, 12, 1),
        time.min,
        tzinfo=market_timezone,
    )

    assert kwargs["end_datetime"] == datetime.combine(
        date(2026, 12, 6),
        time.max,
        tzinfo=market_timezone,
    )
    assert kwargs["need_extended_hours_data"] is False

def test_historical_prices_rejects_invalid_date_range(provider):
    with pytest.raises(ValueError):
        provider.get_historical_prices(
            "SPY",
            start_date=date(2026, 12, 6),
            end_date=date(2026, 12, 1),
        )


def test_provider_does_not_require_live_schwab_package(client):
    provider = SchwabMarketDataProvider(client)

    assert provider is not None


def test_numeric_helpers_reject_non_finite_values():
    with pytest.raises(SchwabDataError, match="finite"):
        SchwabMarketDataProvider._required_number(
            {"price": float("nan")}, "price"
        )

    with pytest.raises(SchwabDataError, match="finite"):
        SchwabMarketDataProvider._optional_number(
            {"price": float("inf")}, "price"
        )


def test_integer_helper_rejects_fractional_values():
    with pytest.raises(SchwabDataError, match="integer"):
        SchwabMarketDataProvider._integer(
            {"volume": 100.5}, "volume", required=True
        )


def test_integer_helper_rejects_negative_values():
    with pytest.raises(SchwabDataError, match="minimum"):
        SchwabMarketDataProvider._integer(
            {"volume": -1}, "volume", required=True
        )


def test_integer_helper_preserves_missing_optional_values():
    assert SchwabMarketDataProvider._integer(
        {}, "volume"
    ) is None

    assert SchwabMarketDataProvider._integer(
        {}, "bidSize", default=0
    ) == 0


def test_integer_helper_rejects_missing_required_values():
    with pytest.raises(SchwabDataError, match="missing"):
        SchwabMarketDataProvider._integer(
            {}, "volume", required=True
        )


def test_json_response_wraps_http_errors():
    class FailedResponse:
        def raise_for_status(self):
            raise RuntimeError("HTTP 500")

        def json(self):
            raise AssertionError("JSON should not be parsed")

    with pytest.raises(SchwabDataError, match="unsuccessful HTTP"):
        SchwabMarketDataProvider._json_response(FailedResponse())


def test_json_response_wraps_invalid_json():
    class InvalidJsonResponse:
        def raise_for_status(self):
            return None

        def json(self):
            raise ValueError("Invalid JSON")

    with pytest.raises(SchwabDataError, match="invalid JSON"):
        SchwabMarketDataProvider._json_response(
            InvalidJsonResponse()
        )


def test_json_response_preserves_valid_payload():
    payload = {"status": "ok"}

    response = FakeResponse(payload)

    assert SchwabMarketDataProvider._json_response(response) == payload


@pytest.mark.parametrize(
    "timestamp",
    [float("nan"), float("inf"), float("-inf")],
)
def test_timestamp_rejects_non_finite_values(timestamp):
    with pytest.raises(SchwabDataError, match="timestamp"):
        SchwabMarketDataProvider._timestamp(timestamp)


@pytest.mark.parametrize("strike_count", [True, 1.5, 0, -1])
def test_option_chain_rejects_invalid_strike_count(provider, strike_count):
    with pytest.raises(ValueError, match="positive integer"):
        provider.get_option_chain("SPY", strike_count=strike_count)


def test_option_chain_rejects_non_string_expiration_map_key(client, provider):
    client.chain_response = FakeResponse(
        {
            "symbol": "SPY",
            "status": "SUCCESS",
            "underlyingPrice": 600.0,
            "callExpDateMap": {20270115: {}},
            "putExpDateMap": {},
        }
    )

    with pytest.raises(SchwabDataError, match="expiration map key"):
        provider.get_option_chain("SPY")


@pytest.mark.parametrize("value", [True, False])
def test_integer_helper_rejects_boolean_values(value):
    with pytest.raises(SchwabDataError, match="Invalid integer"):
        SchwabMarketDataProvider._integer(
            {"volume": value},
            "volume",
            required=True,
        )
