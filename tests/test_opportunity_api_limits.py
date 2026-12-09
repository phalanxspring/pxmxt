
"""HTTP integration tests for opportunity resource protection."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Event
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
from app.api.routes import opportunities
from app.analytics.ranking import RankingConfig, RankingProfile
from app.data.services.market_data import (
    MarketDataServiceError,
)
from app.main import app
from app.services.opportunity_diagnostics import (
    summarize_opportunity_quality,
)
from app.services.opportunity_input import (
    prepare_opportunity_input,
)
from app.services.opportunity_concurrency import (
    OpportunityConcurrencyController,
)
from app.services.opportunity_discovery import (
    OpportunityDiscoveryResult,
    OpportunityDiscoveryService,
)
from app.services.opportunity_limits import (
    DEFAULT_OPPORTUNITY_LIMITS,
    OpportunityResourceLimitError,
)


ENDPOINT = "/api/v1/opportunities/SPY"


def make_result():
    from app.data.options import OptionChain

    now = datetime.now(timezone.utc)

    chain = OptionChain(
        underlying_symbol="SPY",
        underlying_price=100.0,
        as_of=now,
        contracts=[],
        metadata=valid_chain_metadata(),
        underlying_observations=(
            valid_underlying_observations(
                "SPY",
                100.0,
                now,
            )
        ),
    )

    prepared = prepare_opportunity_input(
        chain,
        evaluated_at=now,
    )

    return OpportunityDiscoveryResult(
        symbol="SPY",
        underlying_price=100.0,
        chain_as_of=now,
        evaluated_at=now,
        profile=(
            RankingProfile.HIGH_PROBABILITY_INCOME
        ),
        contract_count=0,
        candidate_count=0,
        eligible_count=0,
        opportunities=(),
        applied_policy=RankingConfig(),
        quality=summarize_opportunity_quality(
            prepared
        ),
    )


@pytest.fixture
def protected_api(monkeypatch):
    controller = (
        OpportunityConcurrencyController()
    )

    service = Mock(
        spec=OpportunityDiscoveryService
    )

    service.discover.return_value = (
        make_result()
    )

    service_factory = Mock(
        return_value=service,
    )

    monkeypatch.setattr(
        opportunities,
        "DEFAULT_OPPORTUNITY_CONTROLLER",
        controller,
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: {"sub": "resource-test-user"},
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_opportunity_discovery_factory,
        lambda: service_factory,
    )

    with TestClient(app) as client:
        yield (
            client,
            controller,
            service_factory,
            service,
        )


def test_valid_request_initializes_service_once(
    protected_api,
):
    client, _, factory, service = protected_api

    response = client.get(ENDPOINT)

    assert response.status_code == 200

    factory.assert_called_once_with()
    service.discover.assert_called_once()


@pytest.mark.parametrize(
    "params",
    [
        {"quantity": 0},
        {"limit": 101},
        {"strike_count": 51},
        {"min_dte": 60, "max_dte": 7},
        {"strategies": ["unknown"]},
        {"risk_free_rate": "nan"},
        {"unknown_parameter": 1},
    ],
)
def test_invalid_query_does_not_initialize_provider(
    protected_api,
    params,
):
    client, _, factory, service = protected_api

    response = client.get(
        ENDPOINT,
        params=params,
    )

    assert response.status_code == 422

    factory.assert_not_called()
    service.discover.assert_not_called()


def test_blank_symbol_does_not_initialize_provider(
    protected_api,
):
    client, _, factory, service = protected_api

    response = client.get(
        "/api/v1/opportunities/%20%20"
    )

    assert response.status_code == 422

    factory.assert_not_called()
    service.discover.assert_not_called()


def test_overloaded_request_does_not_initialize_provider(
    protected_api,
):
    client, controller, factory, service = protected_api

    with controller.acquire():
        response = client.get(ENDPOINT)

    assert response.status_code == 503

    assert response.headers["Retry-After"] == str(
        DEFAULT_OPPORTUNITY_LIMITS.retry_after_seconds
    )

    assert response.json() == {
        "detail": (
            "Opportunity discovery capacity is exhausted."
        )
    }

    factory.assert_not_called()
    service.discover.assert_not_called()


def test_invalid_query_is_rejected_before_admission(
    protected_api,
):
    client, controller, factory, _ = protected_api

    with controller.acquire():
        response = client.get(
            ENDPOINT,
            params={"quantity": 0},
        )

    assert response.status_code == 422

    factory.assert_not_called()


def test_health_remains_available_during_discovery(
    protected_api,
):
    client, controller, factory, _ = protected_api

    with controller.acquire():
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

    factory.assert_not_called()


def test_service_initialization_occurs_inside_slot(
    protected_api,
):
    client, controller, factory, service = protected_api

    from app.services.opportunity_concurrency import (
        OpportunityCapacityError,
    )

    def construct_service():
        with pytest.raises(
            OpportunityCapacityError
        ):
            with controller.acquire():
                pytest.fail(
                    "Factory ran outside admission control."
                )

        return service

    factory.side_effect = construct_service

    response = client.get(ENDPOINT)

    assert response.status_code == 200


def test_resource_limit_error_is_sanitized(
    protected_api,
):
    client, _, _, service = protected_api

    service.discover.side_effect = (
        OpportunityResourceLimitError(
            "Sensitive internal workload details"
        )
    )

    response = client.get(ENDPOINT)

    assert response.status_code == 422

    assert response.json() == {
        "detail": (
            "Opportunity discovery exceeds the "
            "computational budget. Narrow the "
            "expiration range or strike count."
        )
    }

    assert (
        "Sensitive internal workload details"
        not in response.text
    )


def test_resource_limit_failure_releases_slot(
    protected_api,
):
    client, _, _, service = protected_api

    service.discover.side_effect = [
        OpportunityResourceLimitError(
            "Workload exceeded"
        ),
        make_result(),
    ]

    first = client.get(ENDPOINT)
    second = client.get(ENDPOINT)

    assert first.status_code == 422
    assert second.status_code == 200


def test_provider_failure_releases_slot(
    protected_api,
):
    client, _, _, service = protected_api

    service.discover.side_effect = [
        MarketDataServiceError(
            "Provider unavailable"
        ),
        make_result(),
    ]

    first = client.get(ENDPOINT)
    second = client.get(ENDPOINT)

    assert first.status_code == 502
    assert second.status_code == 200


def test_factory_failure_releases_slot(
    protected_api,
):
    from fastapi import HTTPException

    client, _, factory, service = protected_api

    factory.side_effect = [
        HTTPException(
            status_code=503,
            detail="Market-data service is unavailable.",
        ),
        service,
    ]

    first = client.get(ENDPOINT)
    second = client.get(ENDPOINT)

    assert first.status_code == 503
    assert second.status_code == 200


def test_invalid_response_returns_internal_error(
    protected_api,
):
    client, _, _, service = protected_api

    service.discover.return_value = {
        "invalid": "internal response"
    }

    response = client.get(ENDPOINT)

    assert response.status_code == 500

    assert response.json() == {
        "detail": (
            "Unable to construct opportunity "
            "discovery response."
        )
    }


def test_response_validation_failure_releases_slot(
    protected_api,
):
    client, _, _, service = protected_api

    service.discover.side_effect = [
        {"invalid": "response"},
        make_result(),
    ]

    first = client.get(ENDPOINT)
    second = client.get(ENDPOINT)

    assert first.status_code == 500
    assert second.status_code == 200


def test_concurrent_http_request_is_rejected(
    protected_api,
):
    client, _, factory, service = protected_api

    entered = Event()
    release = Event()

    def hold_discovery(*args, **kwargs):
        entered.set()

        if not release.wait(timeout=10):
            raise AssertionError(
                "Timed out waiting for test release."
            )

        return make_result()

    service.discover.side_effect = hold_discovery

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:

        first = executor.submit(
            client.get,
            ENDPOINT,
        )

        try:
            assert entered.wait(timeout=5)

            second = executor.submit(
                client.get,
                ENDPOINT,
            )

            rejected = second.result(timeout=5)

            assert rejected.status_code == 503

            assert rejected.headers[
                "Retry-After"
            ] == "5"

            assert not first.done()

            factory.assert_called_once_with()

            service.discover.assert_called_once()

            health = client.get("/health")

            assert health.status_code == 200

        finally:
            release.set()

        accepted = first.result(timeout=5)

    assert accepted.status_code == 200

    service.discover.side_effect = None

    recovered = client.get(ENDPOINT)

    assert recovered.status_code == 200

    assert factory.call_count == 2


def test_openapi_documents_resource_errors(
    protected_api,
):
    schema = app.openapi()

    endpoint = schema["paths"][
        "/api/v1/opportunities/{symbol}"
    ]["get"]

    responses = endpoint["responses"]

    assert "422" in responses
    assert "500" in responses
    assert "502" in responses
    assert "503" in responses

    assert "Retry-After" in (
        responses["503"]["headers"]
    )
def test_internal_factory_value_error_returns_500(
    protected_api,
):
    client, controller, factory, service = protected_api

    factory.side_effect = ValueError(
        "Sensitive internal configuration error"
    )

    response = client.get(ENDPOINT)

    assert response.status_code == 500
    assert response.json() == {
        "detail": (
            "Unable to initialize opportunity "
            "discovery service."
        ),
    }

    service.discover.assert_not_called()

    with controller.acquire():
        pass


@pytest.mark.parametrize(
    ("contract_count", "max_contracts", "max_pairs"),
    [
        (11, 10, 1000),
        (5, 100, 9),
    ],
    ids=[
        "actual-contract-limit",
        "actual-pair-limit",
    ],
)
def test_real_discovery_resource_limits_over_http(
    protected_api,
    contract_count,
    max_contracts,
    max_pairs,
):
    from tests.support.expiration_fixtures import fixture_expiration

    from app.data.options import (
        OptionChain,
        OptionContract,
        OptionQuote,
    )
    from app.data.providers.base import (
        MarketDataProvider,
    )
    from app.data.services.market_data import (
        MarketDataService,
    )
    from app.services.opportunity_limits import (
        OpportunityResourceLimits,
    )

    client, controller, factory, _ = protected_api

    now = datetime.now(timezone.utc)

    contracts = [
        OptionQuote(
            contract=OptionContract(
                underlying_symbol="SPY",
                contract_symbol=f"P{index}",
                option_type="put",
                strike=80.0 + index,
                expiration=(
                    fixture_expiration(now)
                ),
                multiplier=100,
                metadata=standard_contract_metadata("SPY"),
            ),
            bid=1.0 + index * 0.25,
            ask=1.1 + index * 0.25,
            bid_size=20,
            ask_size=20,
            volume=500,
            open_interest=2000,
            implied_volatility=0.25,
            underlying_price=100.0,
            quote_timestamp=now,
            source="test",
        )
        for index in range(contract_count)
    ]

    chain = OptionChain(
        underlying_symbol="SPY",
        underlying_price=100.0,
        as_of=now,
        contracts=contracts,
        metadata=valid_chain_metadata(),
        underlying_observations=(
            valid_underlying_observations(
                "SPY",
                100.0,
                now,
            )
        ),
    )

    provider = Mock(spec=MarketDataProvider)

    provider.get_option_chain.return_value = chain

    limits = OpportunityResourceLimits(
        max_contracts=max_contracts,
        max_pair_evaluations=max_pairs,
    )

    service = OpportunityDiscoveryService(
        MarketDataService(provider),
        limits=limits,
    )

    factory.return_value = service

    response = client.get(
        ENDPOINT,
        params={
            "strategies": "bull_put",
            "max_quote_age_seconds": 30,
        },
    )

    assert response.status_code == 422

    assert response.json() == {
        "detail": (
            "Opportunity discovery exceeds the "
            "computational budget. Narrow the "
            "expiration range or strike count."
        ),
    }

    factory.assert_called_once_with()
    provider.get_option_chain.assert_called_once()

    assert "Retry-After" not in response.headers

    with controller.acquire():
        pass

    provider.get_option_chain.return_value = (
        chain.model_copy(
            update={"contracts": []},
        )
    )

    recovered = client.get(ENDPOINT)

    assert recovered.status_code == 200
    assert recovered.json()["returned_count"] == 0


def test_provider_resource_limit_error_is_sanitized(
    protected_api,
):
    from app.data.resource_limits import (
        MarketDataResourceLimitError,
    )

    client, _, _, service = protected_api

    service.discover.side_effect = (
        MarketDataResourceLimitError(
            "Sensitive internal provider workload details"
        )
    )

    response = client.get(ENDPOINT)

    assert response.status_code == 422

    assert response.json() == {
        "detail": (
            "Opportunity discovery exceeds the "
            "computational budget. Narrow the "
            "expiration range or strike count."
        )
    }

    assert (
        "Sensitive internal provider workload details"
        not in response.text
    )

    assert "Retry-After" not in response.headers


def test_provider_resource_limit_failure_releases_slot(
    protected_api,
):
    from app.data.resource_limits import (
        MarketDataResourceLimitError,
    )

    client, controller, factory, service = protected_api

    service.discover.side_effect = [
        MarketDataResourceLimitError(
            "Provider contract budget exceeded"
        ),
        make_result(),
    ]

    first = client.get(ENDPOINT)

    assert first.status_code == 422
    assert "Retry-After" not in first.headers

    with controller.acquire():
        pass

    second = client.get(ENDPOINT)

    assert second.status_code == 200
    assert factory.call_count == 2
    assert service.discover.call_count == 2


@pytest.mark.parametrize(
    "changes,detail",
    [
        ({"applied_policy": None},
         "Unable to construct opportunity discovery response."),
        ({"applied_policy": RankingConfig(maximum_loss=501)},
         "Discovery response policy differs from request."),
        ({"applied_policy": RankingConfig(research_mode=True)},
         "Discovery response policy differs from request."),
        ({"profile": RankingProfile("balanced")},
         "Discovery response policy differs from request."),
    ],
    ids=["missing-policy", "threshold-mismatch", "research-mismatch", "profile-mismatch"],
)
def test_invalid_applied_policy_releases_slot(protected_api, changes, detail):
    from dataclasses import replace

    client, controller, factory, service = protected_api
    valid = make_result()
    service.discover.side_effect = [replace(valid, **changes), valid]

    first = client.get(ENDPOINT)
    assert first.status_code == 500
    assert first.json() == {"detail": detail}
    assert "Retry-After" not in first.headers

    with controller.acquire():
        pass

    second = client.get(ENDPOINT)
    assert second.status_code == 200
    assert second.json()["applied_policy"]["research_mode"] is False
    assert factory.call_count == 2
    assert service.discover.call_count == 2
