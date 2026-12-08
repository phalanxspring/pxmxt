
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

@pytest.mark.parametrize(
    ("start_date", "end_date", "timestamp"),
    [
        (
            "2026-12-01",
            "2026-12-01",
            datetime(2026, 12, 1, 21, 0, tzinfo=timezone.utc),
        ),
        (
            "2024-02-29",
            "2024-02-29",
            datetime(2024, 2, 29, 21, 0, tzinfo=timezone.utc),
        ),
    ],
)
def test_get_historical_prices_accepts_single_day_boundaries(
    api_client,
    start_date,
    end_date,
    timestamp,
):
    client, service = api_client

    bar = HistoricalPriceBar(
        timestamp=timestamp,
        open=100.0,
        high=105.0,
        low=99.0,
        close=103.0,
        volume=500000,
    )
    service.get_historical_prices.return_value = [bar]

    response = client.get(
        "/api/v1/market-data/history/SPY",
        params={
            "start_date": start_date,
            "end_date": end_date,
        },
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["timestamp"] == timestamp.isoformat().replace(
        "+00:00", "Z"
    )

    service.get_historical_prices.assert_called_once_with(
        "SPY",
        start_date=date.fromisoformat(start_date),
        end_date=date.fromisoformat(end_date),
    )


def test_get_historical_prices_forwards_both_range_boundaries(api_client):
    client, service = api_client

    bars = [
        HistoricalPriceBar(
            timestamp=datetime(2024, 2, 28, 21, 0, tzinfo=timezone.utc),
            open=100.0,
            high=105.0,
            low=99.0,
            close=103.0,
            volume=500000,
        ),
        HistoricalPriceBar(
            timestamp=datetime(2024, 2, 29, 21, 0, tzinfo=timezone.utc),
            open=103.0,
            high=108.0,
            low=102.0,
            close=106.0,
            volume=600000,
        ),
        HistoricalPriceBar(
            timestamp=datetime(2024, 3, 1, 21, 0, tzinfo=timezone.utc),
            open=106.0,
            high=110.0,
            low=104.0,
            close=109.0,
            volume=700000,
        ),
    ]
    service.get_historical_prices.return_value = bars

    response = client.get(
        "/api/v1/market-data/history/SPY",
        params={
            "start_date": "2024-02-28",
            "end_date": "2024-03-01",
        },
    )

    assert response.status_code == 200
    returned_bars = response.json()
    assert len(returned_bars) == 3
    assert returned_bars[0]["timestamp"] == "2024-02-28T21:00:00Z"
    assert returned_bars[-1]["timestamp"] == "2024-03-01T21:00:00Z"

    service.get_historical_prices.assert_called_once_with(
        "SPY",
        start_date=date(2024, 2, 28),
        end_date=date(2024, 3, 1),
    )


@pytest.mark.parametrize(
    ("start_date", "end_date"),
    [
        ("2024-02-30", "2024-03-01"),
        ("2023-02-29", "2023-03-01"),
        ("2024-01-01", "2024-13-01"),
    ],
)
def test_get_historical_prices_rejects_impossible_calendar_dates(
    api_client,
    start_date,
    end_date,
):
    client, service = api_client

    response = client.get(
        "/api/v1/market-data/history/SPY",
        params={
            "start_date": start_date,
            "end_date": end_date,
        },
    )

    assert response.status_code == 422
    service.get_historical_prices.assert_not_called()


def test_option_chain_http_preserves_ingestion_report(
    api_client,
):
    from app.data.option_ingestion import (
        OptionChainIngestionReport,
        RejectedOptionQuote,
    )

    client, service = api_client

    chain = make_option_chain()

    report = OptionChainIngestionReport(
        provider_reported_contract_count=4,
        raw_contract_count=4,
        excluded_contract_count=2,
        normalized_contract_count=1,
        rejected_quotes=(
            RejectedOptionQuote(
                contract_symbol="QUARANTINED0",
                reasons=("crossed_market",),
                observed_bid=5.30,
                observed_ask=5.20,
            ),
        ),
    )

    chain = OptionChain.model_validate(
        {
            **chain.model_dump(),
            "ingestion_report": report,
        }
    )

    service.get_option_chain.return_value = chain

    response = client.get(
        "/api/v1/market-data/option-chains/SPY"
    )

    assert response.status_code == 200, response.text

    payload = response.json()

    assert payload["ingestion_report"] == (
        report.model_dump(mode="json")
    )

    assert len(payload["contracts"]) == 1

    symbols = {
        quote["contract"]["contract_symbol"]
        for quote in payload["contracts"]
    }

    assert "QUARANTINED0" not in symbols

    assert payload["ingestion_report"]["raw_contract_count"] == (
        payload["ingestion_report"]["excluded_contract_count"]
        + len(payload["contracts"])
        + len(payload["ingestion_report"]["rejected_quotes"])
    )


def test_option_chain_http_preserves_missing_ingestion_report(
    api_client,
):
    client, service = api_client

    service.get_option_chain.return_value = make_option_chain()

    response = client.get(
        "/api/v1/market-data/option-chains/SPY"
    )

    assert response.status_code == 200, response.text
    assert response.json()["ingestion_report"] is None


@pytest.mark.parametrize("strike_count", [1, 50])
def test_option_chain_accepts_resource_boundary(
    api_client,
    strike_count,
):
    client, service = api_client
    service.get_option_chain.return_value = make_option_chain()

    response = client.get(
        "/api/v1/market-data/option-chains/SPY",
        params={"strike_count": strike_count},
    )

    assert response.status_code == 200

    service.get_option_chain.assert_called_once_with(
        "SPY",
        from_date=None,
        to_date=None,
        option_type=None,
        strike_count=strike_count,
    )


@pytest.mark.parametrize("strike_count", [51, 1000000])
def test_option_chain_rejects_excessive_strike_count(
    api_client,
    strike_count,
):
    client, service = api_client
    service.get_option_chain.return_value = make_option_chain()

    response = client.get(
        "/api/v1/market-data/option-chains/SPY",
        params={"strike_count": strike_count},
    )

    assert response.status_code == 422
    service.get_option_chain.assert_not_called()


def test_option_chain_provider_resource_error_is_sanitized(
    api_client,
):
    from app.data.resource_limits import (
        MarketDataResourceLimitError,
    )

    client, service = api_client

    service.get_option_chain.side_effect = (
        MarketDataResourceLimitError(
            "Sensitive internal provider workload details"
        )
    )

    response = client.get(
        "/api/v1/market-data/option-chains/SPY"
    )

    assert response.status_code == 422

    assert response.json() == {
        "detail": (
            "Option-chain request exceeds the resource "
            "budget. Narrow the expiration range "
            "or strike count."
        )
    }

    assert (
        "Sensitive internal provider workload details"
        not in response.text
    )

    assert "Retry-After" not in response.headers


def test_option_chain_openapi_documents_strike_ceiling():
    from app.data.resource_limits import (
        DEFAULT_MAX_OPTION_STRIKES,
    )

    endpoint = app.openapi()["paths"][
        "/api/v1/market-data/option-chains/{symbol}"
    ]["get"]

    parameter = next(
        item
        for item in endpoint["parameters"]
        if item["name"] == "strike_count"
    )

    schema = parameter["schema"]

    alternatives = schema.get("anyOf", [schema])

    integer_schema = next(
        item
        for item in alternatives
        if item.get("type") == "integer"
    )

    assert (
        integer_schema["maximum"]
        == DEFAULT_MAX_OPTION_STRIKES
    )

    assert parameter["required"] is False
