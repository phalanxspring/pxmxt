
from unittest.mock import Mock

from fastapi.testclient import TestClient

from app.api.dependencies import get_market_data_service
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
    factory_mock.assert_called_once_with()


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
