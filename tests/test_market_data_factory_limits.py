
"""Tests for market-data factory resource-limit integration."""

from unittest.mock import Mock

import pytest

from app.data.providers import schwab
from app.data.providers import schwab_auth
from app.data.services import factory
from app.data.services.market_data import (
    MarketDataService,
    MarketDataServiceError,
)
from app.services.opportunity_limits import (
    DEFAULT_OPPORTUNITY_LIMITS,
)


@pytest.fixture
def factory_dependencies(monkeypatch):
    client = Mock()
    provider = Mock()

    client_factory = Mock(
        return_value=client,
    )

    provider_factory = Mock(
        return_value=provider,
    )

    monkeypatch.setattr(
        factory,
        "load_dotenv",
        lambda: None,
    )

    monkeypatch.setenv(
        "MARKET_DATA_PROVIDER",
        "schwab",
    )

    monkeypatch.setattr(
        schwab_auth,
        "get_schwab_client",
        client_factory,
    )

    monkeypatch.setattr(
        schwab,
        "SchwabMarketDataProvider",
        provider_factory,
    )

    return (
        client,
        provider,
        client_factory,
        provider_factory,
    )


def test_factory_preserves_unlimited_default(
    factory_dependencies,
):
    (
        client,
        provider,
        client_factory,
        provider_factory,
    ) = factory_dependencies

    service = factory.create_market_data_service()

    assert isinstance(service, MarketDataService)
    assert service._provider is provider

    client_factory.assert_called_once_with()

    provider_factory.assert_called_once_with(
        client,
        max_contracts=None,
    )


def test_factory_accepts_explicit_none_limit(
    factory_dependencies,
):
    (
        client,
        _,
        _,
        provider_factory,
    ) = factory_dependencies

    factory.create_market_data_service(
        max_contracts=None,
    )

    provider_factory.assert_called_once_with(
        client,
        max_contracts=None,
    )


@pytest.mark.parametrize(
    "limit",
    [
        1,
        100,
        1000,
        5000,
    ],
)
def test_factory_forwards_contract_limit(
    factory_dependencies,
    limit,
):
    (
        client,
        provider,
        client_factory,
        provider_factory,
    ) = factory_dependencies

    service = factory.create_market_data_service(
        max_contracts=limit,
    )

    assert service._provider is provider

    client_factory.assert_called_once_with()

    provider_factory.assert_called_once_with(
        client,
        max_contracts=limit,
    )


def test_factory_accepts_default_opportunity_limit(
    factory_dependencies,
):
    (
        client,
        _,
        _,
        provider_factory,
    ) = factory_dependencies

    limit = DEFAULT_OPPORTUNITY_LIMITS.max_contracts

    factory.create_market_data_service(
        max_contracts=limit,
    )

    provider_factory.assert_called_once_with(
        client,
        max_contracts=limit,
    )


@pytest.mark.parametrize(
    "limit",
    [
        0,
        -1,
        True,
        False,
        1.5,
        "1000",
        float("inf"),
        float("nan"),
        [],
        {},
    ],
)
def test_factory_rejects_invalid_limits_before_authentication(
    factory_dependencies,
    limit,
):
    (
        _,
        _,
        client_factory,
        provider_factory,
    ) = factory_dependencies

    with pytest.raises(
        MarketDataServiceError,
        match="max_contracts must be a positive integer",
    ):
        factory.create_market_data_service(
            max_contracts=limit,
        )

    client_factory.assert_not_called()
    provider_factory.assert_not_called()


def test_factory_supports_explicit_provider_and_limit(
    factory_dependencies,
    monkeypatch,
):
    (
        client,
        _,
        _,
        provider_factory,
    ) = factory_dependencies

    monkeypatch.setenv(
        "MARKET_DATA_PROVIDER",
        "unsupported",
    )

    factory.create_market_data_service(
        "schwab",
        max_contracts=1000,
    )

    provider_factory.assert_called_once_with(
        client,
        max_contracts=1000,
    )


def test_factory_rejects_unsupported_provider_before_authentication(
    factory_dependencies,
):
    (
        _,
        _,
        client_factory,
        provider_factory,
    ) = factory_dependencies

    with pytest.raises(
        MarketDataServiceError,
        match="Unsupported market-data provider",
    ):
        factory.create_market_data_service(
            "unsupported",
            max_contracts=1000,
        )

    client_factory.assert_not_called()
    provider_factory.assert_not_called()


def test_factory_wraps_authentication_failure(
    factory_dependencies,
):
    (
        _,
        _,
        client_factory,
        provider_factory,
    ) = factory_dependencies

    client_factory.side_effect = (
        schwab_auth.SchwabAuthError(
            "Simulated authentication failure."
        )
    )

    with pytest.raises(
        MarketDataServiceError,
        match="Unable to initialize Schwab market data",
    ) as error:
        factory.create_market_data_service(
            max_contracts=1000,
        )

    assert isinstance(
        error.value.__cause__,
        schwab_auth.SchwabAuthError,
    )

    provider_factory.assert_not_called()


def test_factory_wraps_provider_initialization_failure(
    factory_dependencies,
):
    (
        _,
        _,
        _,
        provider_factory,
    ) = factory_dependencies

    provider_factory.side_effect = RuntimeError(
        "Simulated provider initialization failure."
    )

    with pytest.raises(
        MarketDataServiceError,
        match="Unable to initialize the Schwab market-data provider",
    ) as error:
        factory.create_market_data_service(
            max_contracts=1000,
        )

    assert isinstance(
        error.value.__cause__,
        RuntimeError,
    )


def test_factory_constructs_real_bounded_provider(
    monkeypatch,
):
    client = Mock()

    monkeypatch.setattr(
        factory,
        "load_dotenv",
        lambda: None,
    )

    monkeypatch.setattr(
        schwab_auth,
        "get_schwab_client",
        lambda: client,
    )

    service = factory.create_market_data_service(
        "schwab",
        max_contracts=1000,
    )

    assert isinstance(
        service,
        MarketDataService,
    )

    assert isinstance(
        service._provider,
        schwab.SchwabMarketDataProvider,
    )

    assert service._provider._client is client
