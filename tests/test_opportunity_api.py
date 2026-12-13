
"""HTTP integration tests for opportunity discovery."""

from datetime import datetime, timedelta, timezone
from tests.support.expiration_fixtures import fixture_expiration
from unittest.mock import Mock

import pytest

from tests.support.market_quality import (
    standard_contract_metadata,
    valid_chain_metadata,
    valid_underlying_observations,
)
from fastapi.testclient import TestClient

from app.api.auth import get_current_user
from app.api.dependencies import (
    get_opportunity_discovery_factory,
)
from app.data.options import (
    OptionChain,
    OptionContract,
    OptionQuote,
)
from app.data.providers.base import MarketDataProvider
from app.data.services.market_data import (
    MarketDataService,
    MarketDataServiceError,
)
from app.main import app
from app.schemas.opportunities import (
    OpportunityDiscoveryResponse,
)
from app.schemas.opportunity_requests import (
    OpportunityDiscoveryRequest,
)
from app.services.opportunity_discovery import (
    OpportunityDiscoveryService,
)


ENDPOINT = "/api/v1/opportunities"


def make_chain(
    symbol="SPY",
    *,
    empty=False,
    stale=False,
):
    """Create synthetic option data relative to current time."""

    now = datetime.now(timezone.utc)
    expiration = fixture_expiration(now)

    timestamp = (
        now - timedelta(minutes=10)
        if stale
        else now
    )

    contracts = [
        ("P90", "put", 90, 1.00, 1.10),
        ("P95", "put", 95, 1.50, 1.60),
        ("P100", "put", 100, 2.50, 2.60),
        ("C100", "call", 100, 2.50, 2.60),
        ("C105", "call", 105, 1.50, 1.60),
        ("C110", "call", 110, 1.00, 1.10),
    ]

    quotes = []

    if not empty:
        for name, option_type, strike, bid, ask in contracts:
            quotes.append(
                OptionQuote(
                    contract=OptionContract(
                        underlying_symbol=symbol,
                        contract_symbol=name,
                        option_type=option_type,
                        strike=strike,
                        expiration=expiration,
                        multiplier=100,
                        metadata=standard_contract_metadata(symbol),
                    ),
                    bid=bid,
                    ask=ask,
                    bid_size=20,
                    ask_size=20,
                    volume=500,
                    open_interest=2000,
                    implied_volatility=0.25,
                    underlying_price=100.0,
                    quote_timestamp=timestamp,
                    source="test",
                )
            )

    return OptionChain(
        underlying_symbol=symbol,
        underlying_price=100.0,
        as_of=now,
        contracts=quotes,
        metadata=valid_chain_metadata(),
        underlying_observations=(
            valid_underlying_observations(
                symbol,
                100.0,
                now,
            )
        ),
    )


@pytest.fixture
def api_client():
    """Authenticated client using the real discovery pipeline."""

    provider = Mock(spec=MarketDataProvider)

    provider.get_option_chain.return_value = make_chain()

    market_data = MarketDataService(provider)

    previous_overrides = (
        app.dependency_overrides.copy()
    )

    app.dependency_overrides[
        get_opportunity_discovery_factory
    ] = lambda: (
        lambda: OpportunityDiscoveryService(market_data)
    )

    app.dependency_overrides[
        get_current_user
    ] = lambda: {
        "sub": "opportunity-test-user",
        "iss": "test-issuer",
        "aud": "test-audience",
    }

    try:
        with TestClient(app) as client:
            yield client, provider
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(
            previous_overrides
        )


def test_discovery_endpoint_returns_ranked_opportunities(
    api_client,
):
    client, provider = api_client

    chain = provider.get_option_chain.return_value
    provider.get_option_chain.return_value = chain.model_copy(update={
        "contracts": [
            quote.model_copy(update={"bid": 3.0, "ask": 3.1})
            if quote.contract.contract_symbol == "P95" else quote
            for quote in chain.contracts
        ],
    })

    response = client.get(
        f"{ENDPOINT}/spy"
    )

    assert response.status_code == 200

    data = response.json()

    validated = (
        OpportunityDiscoveryResponse.model_validate(
            data
        )
    )

    assert validated.symbol == "SPY"
    assert validated.underlying_price == 100.0
    assert validated.contract_count == 6

    assert validated.profile.value == (
        "high_probability_income"
    )

    assert validated.applied_policy.research_mode is False
    assert validated.returned_count > 0

    assert validated.returned_count == len(
        validated.opportunities
    )

    assert (
        validated.returned_count
        <= validated.eligible_count
        <= validated.candidate_count
    )

    for ranked in validated.opportunities:
        opportunity = ranked.opportunity

        assert opportunity.strategy in {
            "bull_put",
            "bear_call",
        }

        assert opportunity.probability_of_profit >= 0.60
        assert opportunity.economics.net_max_loss <= 500.0
        assert opportunity.net_probability_of_profit >= 0.60
        assert opportunity.expected_net_pnl > 0

    provider.get_option_chain.assert_called_once()

    args, kwargs = (
        provider.get_option_chain.call_args
    )

    assert args[0] == "SPY"
    assert kwargs["strike_count"] == 20
    assert kwargs["option_type"] is None

    assert (
        kwargs["to_date"] - kwargs["from_date"]
    ).days == 53


def test_discovery_endpoint_preserves_ranking_order(
    api_client,
):
    client, _ = api_client

    response = client.get(
        f"{ENDPOINT}/SPY",
        params={
            "research_mode": True,
            "minimum_probability_of_profit": 0,
            "maximum_loss": 10000,
        },
    )

    assert response.status_code == 200

    opportunities = response.json()["opportunities"]

    assert len(opportunities) > 1

    scores = [
        item["score"]
        for item in opportunities
    ]

    assert scores == sorted(
        scores,
        reverse=True,
    )


@pytest.mark.parametrize(
    ("strategy", "option_type"),
    [
        ("bull_put", "put"),
        ("bear_put", "put"),
        ("bull_call", "call"),
        ("bear_call", "call"),
    ],
)
def test_discovery_endpoint_supports_single_strategy(
    api_client,
    strategy,
    option_type,
):
    client, provider = api_client

    response = client.get(
        f"{ENDPOINT}/SPY",
        params={
            "research_mode": True,
            "strategies": strategy,
            "minimum_probability_of_profit": 0,
            "maximum_loss": 10000,
        },
    )

    assert response.status_code == 200

    opportunities = response.json()["opportunities"]

    assert opportunities

    assert all(
        item["opportunity"]["strategy"] == strategy
        for item in opportunities
    )

    assert (
        provider.get_option_chain.call_args
        .kwargs["option_type"]
        == option_type
    )


def test_discovery_endpoint_supports_repeated_strategies(
    api_client,
):
    client, provider = api_client

    response = client.get(
        f"{ENDPOINT}/SPY",
        params=[
            ("research_mode", "true"),
            ("strategies", "bull_put"),
            ("strategies", "bear_call"),
            ("strategies", "bull_call"),
            ("strategies", "bear_put"),
            ("minimum_probability_of_profit", "0"),
            ("maximum_loss", "10000"),
        ],
    )

    assert response.status_code == 200

    strategies = {
        item["opportunity"]["strategy"]
        for item in response.json()["opportunities"]
    }

    assert strategies == {
        "bull_put",
        "bear_call",
        "bull_call",
        "bear_put",
    }

    assert (
        provider.get_option_chain.call_args
        .kwargs["option_type"]
        is None
    )


@pytest.mark.parametrize(
    "profile",
    [
        "high_probability_income",
        "balanced",
        "maximum_expected_value",
    ],
)
def test_discovery_endpoint_supports_ranking_profiles(
    api_client,
    profile,
):
    client, _ = api_client

    response = client.get(
        f"{ENDPOINT}/SPY",
        params={
            "research_mode": True,
            "profile": profile,
            "minimum_probability_of_profit": 0,
            "maximum_loss": 10000,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["profile"] == profile
    assert data["opportunities"]

    assert all(
        item["profile"] == profile
        for item in data["opportunities"]
    )


def test_discovery_endpoint_preserves_counts_when_limited(
    api_client,
):
    client, _ = api_client

    response = client.get(
        f"{ENDPOINT}/SPY",
        params={
            "research_mode": True,
            "limit": 1,
            "minimum_probability_of_profit": 0,
            "maximum_loss": 10000,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["returned_count"] == 1
    assert len(data["opportunities"]) == 1
    assert data["eligible_count"] > 1


def test_discovery_endpoint_forwards_provider_filters(
    api_client,
):
    client, provider = api_client

    response = client.get(
        f"{ENDPOINT}/SPY",
        params={
            "strategies": "bull_put",
            "min_dte": 10,
            "max_dte": 45,
            "strike_count": 15,
        },
    )

    assert response.status_code == 200

    args, kwargs = (
        provider.get_option_chain.call_args
    )

    assert args[0] == "SPY"
    assert kwargs["option_type"] == "put"
    assert kwargs["strike_count"] == 15

    assert (
        kwargs["to_date"] - kwargs["from_date"]
    ).days == 35


def test_discovery_endpoint_preserves_commissions(
    api_client,
):
    client, _ = api_client

    response = client.get(
        f"{ENDPOINT}/SPY",
        params={
            "research_mode": True,
            "quantity": 2,
            "commission_per_contract_per_leg": 0.65,
            "minimum_probability_of_profit": 0,
            "maximum_loss": 10000,
        },
    )

    assert response.status_code == 200

    opportunities = response.json()["opportunities"]

    assert opportunities

    for ranked in opportunities:
        opportunity = ranked["opportunity"]

        assert opportunity["analysis"]["quantity"] == 2

        assert opportunity["commission_cost"] == (
            pytest.approx(2.60)
        )

        assert opportunity["expected_net_pnl"] == (
            pytest.approx(
                opportunity["expected_gross_pnl"]
                - opportunity["commission_cost"]
            )
        )


def test_discovery_endpoint_handles_empty_chain(
    api_client,
):
    client, provider = api_client

    provider.get_option_chain.return_value = (
        make_chain(empty=True)
    )

    response = client.get(
        f"{ENDPOINT}/SPY"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["contract_count"] == 0
    assert data["candidate_count"] == 0
    assert data["eligible_count"] == 0
    assert data["returned_count"] == 0
    assert data["opportunities"] == []


def test_discovery_endpoint_rejects_stale_quotes(
    api_client,
):
    client, provider = api_client

    provider.get_option_chain.return_value = (
        make_chain(stale=True)
    )

    response = client.get(
        f"{ENDPOINT}/SPY"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["contract_count"] == 6
    assert data["candidate_count"] == 0
    assert data["opportunities"] == []


def test_discovery_endpoint_applies_risk_filter(
    api_client,
):
    client, _ = api_client

    response = client.get(
        f"{ENDPOINT}/SPY",
        params={
            "maximum_loss": 1,
            "minimum_probability_of_profit": 0,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["candidate_count"] > 0
    assert data["eligible_count"] == 0
    assert data["opportunities"] == []


@pytest.mark.parametrize(
    "params",
    [
        {"quantity": 0},
        {"quantity": 101},
        {"quantity": "invalid"},
        {"min_dte": -1},
        {"max_dte": 366},
        {"min_dte": 60, "max_dte": 30},
        {"strike_count": 0},
        {"strike_count": 51},
        {"limit": 0},
        {"limit": 101},
        {"minimum_probability_of_profit": -0.1},
        {"minimum_probability_of_profit": 1.1},
        {"maximum_loss": 0},
        {"maximum_loss": 100001},
        {"minimum_volume": -1},
        {"minimum_open_interest": -1},
        {"maximum_leg_spread_pct": 101},
        {"max_quote_age_seconds": 301},
        {"risk_free_rate": 0.26},
        {"dividend_yield": -0.01},
        {"commission_per_contract_per_leg": 26},
        {"profile": "invalid"},
        {"strategies": "invalid"},
        {"strategies": ""},
        {"strategies": ["bull_put", "bull_put"]},
        {"unexpected_parameter": "value"},
        {"maximum_loss": "nan"},
        {"risk_free_rate": "inf"},
        {"dividend_yield": "-inf"},
    ],
)
def test_discovery_endpoint_rejects_invalid_queries(
    api_client,
    params,
):
    client, provider = api_client

    response = client.get(
        f"{ENDPOINT}/SPY",
        params=params,
    )

    assert response.status_code == 422

    provider.get_option_chain.assert_not_called()


@pytest.mark.parametrize(
    "symbol",
    [
        "%20%20%20",
        "A" * 33,
    ],
)
def test_discovery_endpoint_rejects_invalid_symbols(
    api_client,
    symbol,
):
    client, provider = api_client

    response = client.get(
        f"{ENDPOINT}/{symbol}"
    )

    assert response.status_code == 422

    provider.get_option_chain.assert_not_called()


def test_discovery_endpoint_sanitizes_provider_errors(
    api_client,
):
    client, provider = api_client

    provider.get_option_chain.side_effect = (
        RuntimeError("Sensitive internal provider details")
    )

    response = client.get(
        f"{ENDPOINT}/SPY"
    )

    assert response.status_code == 502

    assert response.json() == {
        "detail": (
            "Unable to retrieve opportunity market data."
        )
    }

    assert (
        "Sensitive internal provider details"
        not in response.text
    )


def test_discovery_endpoint_rejects_mismatched_symbol(
    api_client,
):
    client, provider = api_client

    provider.get_option_chain.return_value = (
        make_chain(symbol="OTHER")
    )

    response = client.get(
        f"{ENDPOINT}/SPY"
    )

    assert response.status_code == 502


def test_discovery_endpoint_forwards_complete_configuration(
    api_client,
    monkeypatch,
):
    client, _ = api_client

    service = Mock(
        spec=OpportunityDiscoveryService
    )

    actual_service = OpportunityDiscoveryService(
        MarketDataService(
            api_client[1]
        )
    )

    service.discover.side_effect = actual_service.discover

    monkeypatch.setitem(
        app.dependency_overrides,
        get_opportunity_discovery_factory,
        lambda: (lambda: service),
    )

    params = {
        "strategies": ["bull_call", "bear_put"],
        "profile": "balanced",
        "quantity": 2,
        "min_dte": 10,
        "max_dte": 45,
        "minimum_probability_of_profit": 0.70,
        "maximum_loss": 1500,
        "minimum_volume": 100,
        "minimum_open_interest": 1000,
        "maximum_leg_spread_pct": 10,
        "max_quote_age_seconds": 15,
        "minimum_remaining_seconds": 60,
        "risk_free_rate": 0.04,
        "dividend_yield": 0.02,
        "commission_per_contract_per_leg": 0.65,
        "strike_count": 30,
        "limit": 10,
    }

    response = client.get(
        f"{ENDPOINT}/SPY",
        params=params,
    )

    assert response.status_code == 200

    expected = (
        OpportunityDiscoveryRequest(
            **params
        ).to_config()
    )

    service.discover.assert_called_once_with(
        "SPY",
        config=expected,
    )


def test_discovery_endpoint_requires_authentication(
    monkeypatch,
):
    from app.data.services import factory

    factory_mock = Mock(
        side_effect=AssertionError(
            "Unauthorized request reached provider factory."
        )
    )

    monkeypatch.setattr(
        factory,
        "create_market_data_service",
        factory_mock,
    )

    with TestClient(app) as client:
        response = client.get(
            f"{ENDPOINT}/SPY"
        )

    assert response.status_code == 401

    assert response.headers[
        "www-authenticate"
    ] == "Bearer"

    factory_mock.assert_not_called()


def test_discovery_endpoint_rejects_invalid_token(
    monkeypatch,
):
    from app.api import auth
    from app.data.services import factory
    from jwt.exceptions import PyJWKClientError

    monkeypatch.setattr(
        auth,
        "_auth_settings",
        lambda: (
            "https://issuer.example",
            "test-audience",
            "https://issuer.example/jwks",
        ),
    )

    jwks = Mock()

    jwks.get_signing_key_from_jwt.side_effect = (
        PyJWKClientError("Invalid token")
    )

    monkeypatch.setattr(
        auth,
        "_get_jwks_client",
        lambda url: jwks,
    )

    factory_mock = Mock()

    monkeypatch.setattr(
        factory,
        "create_market_data_service",
        factory_mock,
    )

    with TestClient(app) as client:
        response = client.get(
            f"{ENDPOINT}/SPY",
            headers={
                "Authorization": "Bearer invalid-token"
            },
        )

    assert response.status_code == 401

    assert response.json()["detail"] == (
        "Invalid access token"
    )

    factory_mock.assert_not_called()


def test_discovery_endpoint_handles_unavailable_provider(
    monkeypatch,
):
    from app.data.services import factory

    factory_mock = Mock(
        side_effect=MarketDataServiceError(
            "Sensitive configuration details"
        )
    )

    monkeypatch.setattr(
        factory,
        "create_market_data_service",
        factory_mock,
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: {"sub": "test-user"},
    )

    with TestClient(app) as client:
        response = client.get(
            f"{ENDPOINT}/SPY"
        )

    assert response.status_code == 503

    assert response.json() == {
        "detail": "Market-data service is unavailable."
    }

    assert (
        "Sensitive configuration details"
        not in response.text
    )


def test_discovery_endpoint_openapi_contract():
    schema = app.openapi()

    endpoint = schema["paths"][
        f"{ENDPOINT}/{{symbol}}"
    ]["get"]

    assert endpoint["security"] == [
        {"HTTPBearer": []}
    ]

    assert "requestBody" not in endpoint

    parameters = {
        item["name"]: item
        for item in endpoint["parameters"]
    }

    assert parameters["symbol"]["in"] == "path"

    for field in OpportunityDiscoveryRequest.model_fields:
        assert parameters[field]["in"] == "query"

    assert {
        "200",
        "401",
        "422",
        "502",
        "503",
    }.issubset(
        endpoint["responses"]
    )



def test_endpoint_exposes_scan_diagnostics(api_client):
    client, provider = api_client
    response = client.get(f"{ENDPOINT}/SPY")
    assert response.status_code == 200
    data = response.json()
    counts = data["scan_diagnostics"]
    assert counts["filtered_contract_count"] == 6
    assert counts["potential_pair_count"] == counts["evaluated_pair_count"] == 6
    assert counts["successful_opportunity_count"] == data["candidate_count"]
    assert counts["evaluated_pair_count"] == counts["successful_opportunity_count"] + counts["rejected_pair_count"]
    provider.get_option_chain.return_value = make_chain(empty=True)
    response = client.get(f"{ENDPOINT}/SPY")
    assert response.status_code == 200
    empty_counts = response.json()["scan_diagnostics"]
    expiration_counts = empty_counts.pop("expiration_rejection_counts")
    assert all(value == 0 for value in empty_counts.values())
    assert len(expiration_counts) == 4
    assert all(value == 0 for value in expiration_counts.values())


@pytest.mark.parametrize("minimum_pop", [0, 1])
def test_endpoint_ranking_diagnostics_accounting(api_client, minimum_pop):
    client, _ = api_client
    response = client.get(f"{ENDPOINT}/SPY", params={
        "research_mode": True,
        "minimum_probability_of_profit": minimum_pop,
        "maximum_loss": 10000,
        "limit": 1,
    })
    assert response.status_code == 200
    data = response.json()
    counts = data["ranking_diagnostics"]
    assert counts["candidate_count"] == data["candidate_count"]
    assert counts["eligible_count"] == data["eligible_count"]
    assert counts["candidate_count"] == counts["eligible_count"] + counts["rejected_candidate_count"]
    assert sum(item["count"] for item in counts["rejection_counts"]) == counts["rejected_candidate_count"]
    assert data["returned_count"] <= 1
    if minimum_pop == 1:
        assert counts["candidate_count"] > 0
        assert counts["eligible_count"] == 0
        assert counts["rejection_counts"] == [{"reason": "insufficient_probability", "count": counts["candidate_count"]}]
    else:
        assert counts["eligible_count"] > data["returned_count"]


@pytest.mark.parametrize("value", ["-1", "nan", "inf", "31536001", "true"])
def test_endpoint_invalid_remaining_time(api_client, value):
    client, provider = api_client
    response = client.get(f"{ENDPOINT}/SPY", params={"minimum_remaining_seconds": value})
    assert response.status_code == 422
    provider.get_option_chain.assert_not_called()


def test_endpoint_expiration_rejections(api_client):
    client, _ = api_client
    response = client.get(f"{ENDPOINT}/SPY", params={"minimum_remaining_seconds": 31536000})
    assert response.status_code == 200
    data = response.json()
    assert data["candidate_count"] == data["eligible_count"] == data["returned_count"] == 0
    counts = data["scan_diagnostics"]
    assert counts["filtered_contract_count"] == counts["rejected_pair_count"] == 0
    assert counts["expiration_rejection_counts"] == {
        "invalid_expiration_count": 0,
        "unsupported_contract_count": 0,
        "expired_count": 0,
        "insufficient_remaining_time_count": 6,
    }


@pytest.mark.parametrize("value", [True, False])
def test_request_rejects_boolean_remaining_time(value):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        OpportunityDiscoveryRequest(minimum_remaining_seconds=value)


@pytest.mark.parametrize("value", [0, 0.5, 31536000])
def test_request_remaining_time_mapping(value):
    assert OpportunityDiscoveryRequest(minimum_remaining_seconds=value).to_config().minimum_remaining_seconds == value


@pytest.mark.parametrize("failure_stage", ["construction", "schedule"])
def test_calendar_failure_is_sanitized_and_recovers(api_client, monkeypatch, caplog, failure_stage):
    from app import market_calendar as mc

    client, provider = api_client
    original = mc.mcal.get_calendar
    secret = "internal-calendar-test-detail"

    def fail(*args, **kwargs):
        raise RuntimeError(secret)

    def broken_provider(*args, **kwargs):
        calendar = Mock(wraps=original(*args, **kwargs))
        calendar.schedule.side_effect = RuntimeError(secret)
        return calendar

    mc._resolve.cache_clear()
    mc._get_provider.cache_clear()
    try:
        with monkeypatch.context() as patch:
            patch.setattr(mc.mcal, "get_calendar", fail if failure_stage == "construction" else broken_provider)
            response = client.get(f"{ENDPOINT}/SPY")
            assert response.status_code == 503
            assert response.json() == {"detail": {
                "code": "market_calendar_unavailable",
                "message": "Unable to resolve market calendar sessions.",
            }}
            assert secret not in response.text
            assert "Retry-After" not in response.headers
            assert secret in caplog.text
        # Do not clear caches before recovery: failed resolution must not be cached.
        recovered = client.get(f"{ENDPOINT}/SPY")
        assert recovered.status_code == 200
        assert provider.get_option_chain.call_count == 2
    finally:
        mc._resolve.cache_clear()
        mc._get_provider.cache_clear()


def test_calendar_closed_expiration_is_not_service_failure(api_client):
    client, provider = api_client
    chain = provider.get_option_chain.return_value
    day = chain.contracts[0].contract.expiration
    while day.weekday() != 5:
        day += timedelta(days=1)
    quotes = [quote.model_copy(update={"contract": quote.contract.model_copy(update={"expiration": day})}) for quote in chain.contracts]
    provider.get_option_chain.return_value = chain.model_copy(update={"contracts": quotes})
    response = client.get(f"{ENDPOINT}/SPY")
    assert response.status_code == 200
    assert response.json()["candidate_count"] == 0
    assert response.json()["scan_diagnostics"]["expiration_rejection_counts"]["invalid_expiration_count"] == len(quotes)


def test_calendar_unavailability_documented():
    response = app.openapi()["paths"][f"{ENDPOINT}/{{symbol}}"] ["get"]["responses"]["503"]
    assert "market calendar unavailable" in response["description"]
