
from unittest.mock import Mock

from fastapi.testclient import TestClient

from app.api.dependencies import get_market_data_service
from app.data.resource_limits import (
    DEFAULT_MAX_OPTION_CONTRACTS,
)
from app.data.services.market_data import MarketDataService
from app.main import app


def test_market_data_dependency_uses_factory(monkeypatch):
    from app.data.services import factory

    expected_service = Mock(spec=MarketDataService)
    factory_mock = Mock(return_value=expected_service)

    monkeypatch.setattr(
        factory,
        "create_market_data_service",
        factory_mock,
    )

    service = get_market_data_service()

    assert service is expected_service
    factory_mock.assert_called_once_with(
        max_contracts=DEFAULT_MAX_OPTION_CONTRACTS,
    )


def test_health_endpoint_does_not_initialize_market_data(monkeypatch):
    from app.data.services import factory

    factory_mock = Mock(
        side_effect=AssertionError(
            "Market-data factory must not run for health checks."
        )
    )

    monkeypatch.setattr(
        factory,
        "create_market_data_service",
        factory_mock,
    )

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    factory_mock.assert_not_called()



def test_opportunity_dependency_constructs_service(
    monkeypatch,
):
    from app.api import dependencies
    from app.data.services import factory
    from app.services.opportunity_limits import (
        DEFAULT_OPPORTUNITY_LIMITS,
    )

    market_data = Mock(spec=MarketDataService)
    expected_service = Mock()

    market_data_factory = Mock(
        return_value=market_data,
    )

    constructor = Mock(
        return_value=expected_service,
    )

    monkeypatch.setattr(
        factory,
        "create_market_data_service",
        market_data_factory,
    )

    monkeypatch.setattr(
        dependencies,
        "OpportunityDiscoveryService",
        constructor,
    )

    deferred_factory = (
        dependencies.get_opportunity_discovery_factory()
    )

    market_data_factory.assert_not_called()
    constructor.assert_not_called()

    result = deferred_factory()

    assert result is expected_service
    assert (
        DEFAULT_OPPORTUNITY_LIMITS.max_contracts
        == DEFAULT_MAX_OPTION_CONTRACTS
    )

    market_data_factory.assert_called_once_with(
        max_contracts=(
            DEFAULT_OPPORTUNITY_LIMITS.max_contracts
        ),
    )

    constructor.assert_called_once_with(
        market_data,
        limits=DEFAULT_OPPORTUNITY_LIMITS,
    )


def test_opportunity_dependency_returns_real_service(
    monkeypatch,
):
    from app.api.dependencies import (
        get_opportunity_discovery_factory,
    )
    from app.data.services import factory
    from app.services.opportunity_discovery import (
        OpportunityDiscoveryService,
    )

    market_data = Mock(spec=MarketDataService)

    monkeypatch.setattr(
        factory,
        "create_market_data_service",
        lambda **kwargs: market_data,
    )

    deferred_factory = (
        get_opportunity_discovery_factory()
    )

    service = deferred_factory()

    assert isinstance(
        service,
        OpportunityDiscoveryService,
    )

    assert market_data.mock_calls == []


def test_market_data_dependency_handles_factory_failure(
    monkeypatch,
):
    import pytest

    from fastapi import HTTPException

    from app.data.services import factory
    from app.data.services.market_data import (
        MarketDataServiceError,
    )

    factory_mock = Mock(
        side_effect=MarketDataServiceError(
            "Sensitive internal provider details"
        ),
    )

    monkeypatch.setattr(
        factory,
        "create_market_data_service",
        factory_mock,
    )

    with pytest.raises(HTTPException) as error:
        get_market_data_service()

    assert error.value.status_code == 503

    assert error.value.detail == (
        "Market-data service is unavailable."
    )

    factory_mock.assert_called_once_with(
        max_contracts=DEFAULT_MAX_OPTION_CONTRACTS,
    )


def test_health_does_not_initialize_discovery_service(
    monkeypatch,
):
    from app.api import dependencies

    constructor = Mock(
        side_effect=AssertionError(
            "Discovery service must not run "
            "for health checks."
        ),
    )

    monkeypatch.setattr(
        dependencies,
        "OpportunityDiscoveryService",
        constructor,
    )

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

    constructor.assert_not_called()
