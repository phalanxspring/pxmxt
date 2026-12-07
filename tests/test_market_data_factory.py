import pytest

from app.data.services import factory
from app.data.services.market_data import (
    MarketDataService,
    MarketDataServiceError,
)


class FakeClient:
    pass


def test_factory_creates_schwab_market_data_service(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(
        factory,
        "load_dotenv",
        lambda: None,
    )

    from app.data.providers.schwab_auth import SchwabAuthError

    def fake_get_client():
        return client

    monkeypatch.setattr(
        "app.data.providers.schwab_auth.get_schwab_client",
        fake_get_client,
    )
    monkeypatch.setenv("MARKET_DATA_PROVIDER", "schwab")

    service = factory.create_market_data_service()

    assert isinstance(service, MarketDataService)
    assert service._provider._client is client


def test_factory_accepts_explicit_provider(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(factory, "load_dotenv", lambda: None)
    monkeypatch.setattr(
        "app.data.providers.schwab_auth.get_schwab_client",
        lambda: client,
    )
    monkeypatch.setenv("MARKET_DATA_PROVIDER", "unsupported")

    service = factory.create_market_data_service("schwab")

    assert isinstance(service, MarketDataService)
    assert service._provider._client is client


def test_factory_rejects_unsupported_provider(monkeypatch):
    monkeypatch.setattr(factory, "load_dotenv", lambda: None)

    with pytest.raises(
        MarketDataServiceError,
        match="Unsupported market-data provider",
    ):
        factory.create_market_data_service("unknown")


@pytest.mark.parametrize("provider", ["", "   ", None])
def test_factory_rejects_empty_provider(provider, monkeypatch):
    monkeypatch.setattr(factory, "load_dotenv", lambda: None)

    if provider is None:
        monkeypatch.delenv("MARKET_DATA_PROVIDER", raising=False)
        with pytest.raises(MarketDataServiceError):
            factory.create_market_data_service("")
    else:
        with pytest.raises(MarketDataServiceError):
            factory.create_market_data_service(provider)


def test_factory_wraps_schwab_auth_error(monkeypatch):
    from app.data.providers.schwab_auth import SchwabAuthError

    monkeypatch.setattr(factory, "load_dotenv", lambda: None)

    def fail_auth():
        raise SchwabAuthError("Authentication unavailable")

    monkeypatch.setattr(
        "app.data.providers.schwab_auth.get_schwab_client",
        fail_auth,
    )

    with pytest.raises(
        MarketDataServiceError,
        match="Unable to initialize Schwab market data",
    ) as exc_info:
        factory.create_market_data_service("schwab")

    assert isinstance(exc_info.value.__cause__, SchwabAuthError)


def test_factory_wraps_unexpected_initialization_error(monkeypatch):
    monkeypatch.setattr(factory, "load_dotenv", lambda: None)

    def fail_init():
        raise RuntimeError("Unexpected initialization failure")

    monkeypatch.setattr(
        "app.data.providers.schwab_auth.get_schwab_client",
        fail_init,
    )

    with pytest.raises(
        MarketDataServiceError,
        match="Unable to initialize the Schwab market-data provider",
    ) as exc_info:
        factory.create_market_data_service("schwab")

    assert isinstance(exc_info.value.__cause__, RuntimeError)


def test_factory_defaults_to_schwab_when_provider_is_not_configured(
    monkeypatch,
):
    client = FakeClient()
    monkeypatch.setattr(factory, "load_dotenv", lambda: None)
    monkeypatch.delenv("MARKET_DATA_PROVIDER", raising=False)
    monkeypatch.setattr(
        "app.data.providers.schwab_auth.get_schwab_client",
        lambda: client,
    )

    service = factory.create_market_data_service()

    assert isinstance(service, MarketDataService)
    assert service._provider._client is client
