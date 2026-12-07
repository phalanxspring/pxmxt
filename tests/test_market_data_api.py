
from datetime import date
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.api.auth import get_current_user
from app.api.dependencies import get_market_data_service
from app.data.options import OptionChain, OptionContract, OptionQuote
from app.data.market import HistoricalPriceBar, UnderlyingQuote
from app.data.services.market_data import (
    MarketDataService,
    MarketDataServiceError,
)
from app.main import app


@pytest.fixture
def api_client():
    """Provide an authenticated API client with an isolated service."""

    service = Mock(spec=MarketDataService)

    def override_service():
        return service

    app.dependency_overrides[get_market_data_service] = override_service
    app.dependency_overrides[get_current_user] = lambda: {
        "sub": "market-data-test-user",
        "iss": "test-issuer",
        "aud": "test-audience",
    }

    try:
        with TestClient(app) as client:
            yield client, service
    finally:
        app.dependency_overrides.clear()


def make_quote(symbol: str = "SPY") -> UnderlyingQuote:
    return UnderlyingQuote(
        symbol=symbol,
        bid=600.10,
        ask=600.12,
        last=600.11,
        quote_timestamp=datetime(
            2026, 12, 6, 20, 0, tzinfo=timezone.utc
        ),
        source="test",
    )


def test_get_underlying_quote_returns_quote(api_client):
    client, service = api_client
    service.get_underlying_quote.return_value = make_quote()

    response = client.get("/api/v1/market-data/quotes/spy")

    assert response.status_code == 200
    assert response.json() == {
        "symbol": "SPY",
        "bid": 600.10,
        "ask": 600.12,
        "last": 600.11,
        "quote_timestamp": "2026-12-06T20:00:00Z",
        "source": "test",
    }
    service.get_underlying_quote.assert_called_once_with("spy")


def test_get_underlying_quote_returns_422_for_invalid_symbol(api_client):
    client, service = api_client
    service.get_underlying_quote.side_effect = ValueError(
        "Symbol cannot be empty."
    )

    response = client.get("/api/v1/market-data/quotes/%20%20%20")

    assert response.status_code == 422
    assert response.json()["detail"] == "Symbol cannot be empty."


def test_get_underlying_quote_returns_502_for_provider_failure(api_client):
    client, service = api_client
    service.get_underlying_quote.side_effect = MarketDataServiceError(
        "Internal provider details"
    )

    response = client.get("/api/v1/market-data/quotes/SPY")

    assert response.status_code == 502
    assert response.json()["detail"] == "Unable to retrieve market data."
    assert "Internal provider details" not in response.text


def test_get_underlying_quote_requires_authentication():
    with TestClient(app) as client:
        response = client.get("/api/v1/market-data/quotes/SPY")

    assert response.status_code == 401

def make_option_chain(symbol: str = "SPY") -> OptionChain:
    timestamp = datetime(2026, 12, 6, 20, 0, tzinfo=timezone.utc)

    contract = OptionContract(
        underlying_symbol=symbol,
        contract_symbol="SPY261218C00600000",
        option_type="call",
        strike=600.0,
        expiration=date(2026, 12, 18),
        multiplier=100,
    )

    quote = OptionQuote(
        contract=contract,
        bid=5.10,
        ask=5.20,
        last=5.15,
        bid_size=10,
        ask_size=12,
        volume=1500,
        open_interest=25000,
        implied_volatility=0.22,
        underlying_price=600.11,
        quote_timestamp=timestamp,
        source="test",
    )

    return OptionChain(
        underlying_symbol=symbol,
        underlying_price=600.11,
        as_of=timestamp,
        contracts=[quote],
    )


def test_get_option_chain_returns_chain_and_forwards_filters(api_client):
    client, service = api_client
    service.get_option_chain.return_value = make_option_chain()

    response = client.get(
        "/api/v1/market-data/option-chains/spy",
        params={
            "from_date": "2026-12-01",
            "to_date": "2026-12-31",
            "option_type": "call",
            "strike_count": 10,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["underlying_symbol"] == "SPY"
    assert data["underlying_price"] == 600.11
    assert data["as_of"] == "2026-12-06T20:00:00Z"
    assert len(data["contracts"]) == 1

    contract = data["contracts"][0]
    assert contract["contract"]["contract_symbol"] == "SPY261218C00600000"
    assert contract["contract"]["option_type"] == "call"
    assert contract["contract"]["strike"] == 600.0
    assert contract["contract"]["expiration"] == "2026-12-18"
    assert contract["bid"] == 5.10
    assert contract["ask"] == 5.20
    assert contract["volume"] == 1500
    assert contract["open_interest"] == 25000
    assert contract["implied_volatility"] == 0.22

    service.get_option_chain.assert_called_once_with(
        "spy",
        from_date=date(2026, 12, 1),
        to_date=date(2026, 12, 31),
        option_type="call",
        strike_count=10,
    )


def test_get_option_chain_supports_optional_filters(api_client):
    client, service = api_client
    service.get_option_chain.return_value = make_option_chain()

    response = client.get(
        "/api/v1/market-data/option-chains/SPY"
    )

    assert response.status_code == 200

    service.get_option_chain.assert_called_once_with(
        "SPY",
        from_date=None,
        to_date=None,
        option_type=None,
        strike_count=None,
    )


@pytest.mark.parametrize(
    "params",
    [
        {"option_type": "invalid"},
        {"strike_count": "0"},
        {"strike_count": "-5"},
        {"from_date": "not-a-date"},
        {"to_date": "not-a-date"},
    ],
)
def test_get_option_chain_rejects_invalid_query_parameters(
    api_client,
    params,
):
    client, service = api_client

    response = client.get(
        "/api/v1/market-data/option-chains/SPY",
        params=params,
    )

    assert response.status_code == 422
    service.get_option_chain.assert_not_called()


def test_get_option_chain_returns_422_for_invalid_date_range(api_client):
    client, service = api_client
    service.get_option_chain.side_effect = ValueError(
        "from_date cannot be after to_date."
    )

    response = client.get(
        "/api/v1/market-data/option-chains/SPY",
        params={
            "from_date": "2026-12-31",
            "to_date": "2026-12-01",
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "from_date cannot be after to_date."
    )


def test_get_option_chain_returns_502_for_provider_failure(api_client):
    client, service = api_client
    service.get_option_chain.side_effect = MarketDataServiceError(
        "Internal provider details"
    )

    response = client.get(
        "/api/v1/market-data/option-chains/SPY"
    )

    assert response.status_code == 502
    assert response.json()["detail"] == (
        "Unable to retrieve option-chain data."
    )
    assert "Internal provider details" not in response.text

def test_get_option_chain_requires_authentication():
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/market-data/option-chains/SPY"
        )

    assert response.status_code == 401

def make_historical_bars():
    return [
        HistoricalPriceBar(
            timestamp=datetime(2026, 12, 1, 21, 0, tzinfo=timezone.utc),
            open=600.0,
            high=605.0,
            low=598.0,
            close=603.0,
            volume=1000000,
        ),
        HistoricalPriceBar(
            timestamp=datetime(2026, 12, 2, 21, 0, tzinfo=timezone.utc),
            open=603.0,
            high=608.0,
            low=601.0,
            close=606.0,
            volume=1200000,
        ),
    ]


def test_get_historical_prices_returns_bars_and_forwards_dates(api_client):
    client, service = api_client
    service.get_historical_prices.return_value = make_historical_bars()

    response = client.get(
        "/api/v1/market-data/history/spy",
        params={
            "start_date": "2026-12-01",
            "end_date": "2026-12-02",
        },
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "timestamp": "2026-12-01T21:00:00Z",
            "open": 600.0,
            "high": 605.0,
            "low": 598.0,
            "close": 603.0,
            "volume": 1000000,
        },
        {
            "timestamp": "2026-12-02T21:00:00Z",
            "open": 603.0,
            "high": 608.0,
            "low": 601.0,
            "close": 606.0,
            "volume": 1200000,
        },
    ]

    service.get_historical_prices.assert_called_once_with(
        "spy",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 2),
    )


def test_get_historical_prices_returns_empty_list(api_client):
    client, service = api_client
    service.get_historical_prices.return_value = []

    response = client.get(
        "/api/v1/market-data/history/SPY",
        params={
            "start_date": "2026-12-01",
            "end_date": "2026-12-02",
        },
    )

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize(
    "params",
    [
        {"end_date": "2026-12-02"},
        {"start_date": "2026-12-01"},
        {"start_date": "invalid", "end_date": "2026-12-02"},
        {"start_date": "2026-12-01", "end_date": "invalid"},
    ],
)
def test_get_historical_prices_rejects_invalid_query_parameters(
    api_client,
    params,
):
    client, service = api_client

    response = client.get(
        "/api/v1/market-data/history/SPY",
        params=params,
    )

    assert response.status_code == 422
    service.get_historical_prices.assert_not_called()


def test_get_historical_prices_returns_422_for_reversed_date_range(
    api_client,
):
    client, service = api_client
    service.get_historical_prices.side_effect = ValueError(
        "start_date cannot be after end_date."
    )

    response = client.get(
        "/api/v1/market-data/history/SPY",
        params={
            "start_date": "2026-12-31",
            "end_date": "2026-12-01",
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "start_date cannot be after end_date."
    )


def test_get_historical_prices_returns_502_for_provider_failure(api_client):
    client, service = api_client
    service.get_historical_prices.side_effect = MarketDataServiceError(
        "Internal provider details"
    )

    response = client.get(
        "/api/v1/market-data/history/SPY",
        params={
            "start_date": "2026-12-01",
            "end_date": "2026-12-02",
        },
    )

    assert response.status_code == 502
    assert response.json()["detail"] == (
        "Unable to retrieve historical market data."
    )
    assert "Internal provider details" not in response.text


def test_get_historical_prices_requires_authentication():
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/market-data/history/SPY",
            params={
                "start_date": "2026-12-01",
                "end_date": "2026-12-02",
            },
        )

    assert response.status_code == 401
