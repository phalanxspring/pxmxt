"""End-to-end market-data resource protection tests."""

from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.api.auth import get_current_user
from app.api.routes import opportunities
from app.data.providers import schwab_auth
from app.data.resource_limits import (
    DEFAULT_MAX_OPTION_CONTRACTS,
    DEFAULT_MAX_OPTION_STRIKES,
)
from app.main import app
from app.services.opportunity_concurrency import (
    OpportunityConcurrencyController,
)
from tests.test_schwab_provider_limits import (
    make_payload,
)


MARKET_ENDPOINT = (
    "/api/v1/market-data/option-chains/TEST"
)

OPPORTUNITY_ENDPOINT = (
    "/api/v1/opportunities/TEST"
)

ENDPOINTS = (
    MARKET_ENDPOINT,
    OPPORTUNITY_ENDPOINT,
)

MARKET_RESOURCE_DETAIL = (
    "Option-chain request exceeds the resource "
    "budget. Narrow the expiration range "
    "or strike count."
)

OPPORTUNITY_RESOURCE_DETAIL = (
    "Opportunity discovery exceeds the "
    "computational budget. Narrow the "
    "expiration range or strike count."
)


def expected_resource_detail(endpoint):
    if endpoint == MARKET_ENDPOINT:
        return MARKET_RESOURCE_DETAIL

    return OPPORTUNITY_RESOURCE_DETAIL


def make_response(payload):
    response = Mock()
    response.json.return_value = payload
    return response


def make_fresh_payload():
    payload = make_payload()
    now = datetime.now(timezone.utc)
    timestamp = int(now.timestamp() * 1000)

    payload.update({
        "isDelayed": False,
        "isChainTruncated": False,
        "numberOfContracts": 0,
        "underlying": {
            "symbol": "TEST",
            "delayed": False,
            "last": 100.0,
            "tradeTime": timestamp,
            "quoteTime": timestamp,
        },
    })

    return payload


@pytest.fixture
def integrated_api(monkeypatch):
    brokerage = Mock()

    oauth_factory = Mock(
        return_value=brokerage,
    )

    controller = (
        OpportunityConcurrencyController()
    )

    monkeypatch.setenv(
        "MARKET_DATA_PROVIDER",
        "schwab",
    )

    monkeypatch.setattr(
        schwab_auth,
        "get_schwab_client",
        oauth_factory,
    )

    monkeypatch.setattr(
        opportunities,
        "DEFAULT_OPPORTUNITY_CONTROLLER",
        controller,
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_current_user,
        lambda: {
            "sub": "resource-integration-user",
        },
    )

    with TestClient(app) as client:
        yield client, brokerage, controller


def test_production_contract_budget():
    assert DEFAULT_MAX_OPTION_CONTRACTS == 1000


def test_production_strike_budget():
    assert DEFAULT_MAX_OPTION_STRIKES == 50


def test_market_data_accepts_exact_contract_budget(
    integrated_api,
):
    client, brokerage, _ = integrated_api

    payload = make_payload(
        put_count=DEFAULT_MAX_OPTION_CONTRACTS,
    )

    payload["numberOfContracts"] = (
        DEFAULT_MAX_OPTION_CONTRACTS
    )

    brokerage.get_option_chain.return_value = (
        make_response(payload)
    )

    response = client.get(MARKET_ENDPOINT)

    assert response.status_code == 200

    data = response.json()

    assert len(data["contracts"]) == (
        DEFAULT_MAX_OPTION_CONTRACTS
    )

    report = data["ingestion_report"]

    assert report["raw_contract_count"] == 1000
    assert report["normalized_contract_count"] == 1000
    assert report["excluded_contract_count"] == 0
    assert report["rejected_quotes"] == []

    brokerage.get_option_chain.assert_called_once()


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_oversized_chain_returns_422(
    integrated_api,
    endpoint,
):
    client, brokerage, _ = integrated_api

    payload = make_payload(
        put_count=DEFAULT_MAX_OPTION_CONTRACTS + 1,
    )

    brokerage.get_option_chain.return_value = (
        make_response(payload)
    )

    response = client.get(endpoint)

    assert response.status_code == 422

    assert response.json() == {
        "detail": expected_resource_detail(endpoint)
    }

    assert "normalization limit" not in response.text
    assert "Retry-After" not in response.headers

    brokerage.get_option_chain.assert_called_once()


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_combined_call_put_budget(
    integrated_api,
    endpoint,
):
    client, brokerage, _ = integrated_api

    payload = make_payload(
        put_count=500,
        call_count=501,
    )

    brokerage.get_option_chain.return_value = (
        make_response(payload)
    )

    response = client.get(endpoint)

    assert response.status_code == 422

    assert response.json() == {
        "detail": expected_resource_detail(endpoint)
    }

    brokerage.get_option_chain.assert_called_once()


def test_excluded_contracts_cannot_bypass_budget(
    integrated_api,
):
    client, brokerage, _ = integrated_api

    payload = make_payload(
        put_count=1,
        call_count=1000,
    )

    brokerage.get_option_chain.return_value = (
        make_response(payload)
    )

    response = client.get(
        MARKET_ENDPOINT,
        params={"option_type": "put"},
    )

    assert response.status_code == 422

    assert response.json() == {
        "detail": MARKET_RESOURCE_DETAIL
    }

    brokerage.get_option_chain.assert_called_once()


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_crossed_quotes_cannot_bypass_budget(
    integrated_api,
    endpoint,
):
    client, brokerage, _ = integrated_api

    payload = make_payload(
        put_count=1001,
    )

    for strikes in payload["putExpDateMap"].values():
        for entries in strikes.values():
            for entry in entries:
                entry["bid"] = 2.0
                entry["ask"] = 1.0

    brokerage.get_option_chain.return_value = (
        make_response(payload)
    )

    response = client.get(endpoint)

    assert response.status_code == 422

    assert response.json() == {
        "detail": expected_resource_detail(endpoint)
    }

    brokerage.get_option_chain.assert_called_once()


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_invalid_identity_is_not_resource_error(
    integrated_api,
    endpoint,
):
    client, brokerage, _ = integrated_api

    payload = make_payload(
        put_count=1,
    )

    for strikes in payload["putExpDateMap"].values():
        for entries in strikes.values():
            entries[0]["symbol"] = (
                "INVALID-OPTION-IDENTITY"
            )

    brokerage.get_option_chain.return_value = (
        make_response(payload)
    )

    response = client.get(endpoint)

    assert response.status_code == 502
    assert "INVALID-OPTION-IDENTITY" not in response.text

    brokerage.get_option_chain.assert_called_once()


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_brokerage_failure_is_not_resource_error(
    integrated_api,
    endpoint,
):
    client, brokerage, _ = integrated_api

    brokerage.get_option_chain.side_effect = (
        ConnectionError(
            "Sensitive synthetic brokerage failure"
        )
    )

    response = client.get(endpoint)

    assert response.status_code == 502

    assert (
        "Sensitive synthetic brokerage failure"
        not in response.text
    )

    brokerage.get_option_chain.assert_called_once()


@pytest.mark.parametrize("endpoint", ENDPOINTS)
def test_excessive_strikes_never_reach_brokerage(
    integrated_api,
    endpoint,
):
    client, brokerage, _ = integrated_api

    response = client.get(
        endpoint,
        params={
            "strike_count": (
                DEFAULT_MAX_OPTION_STRIKES + 1
            ),
        },
    )

    assert response.status_code == 422

    brokerage.get_option_chain.assert_not_called()


def test_discovery_recovers_after_provider_rejection(
    integrated_api,
):
    client, brokerage, controller = integrated_api

    brokerage.get_option_chain.side_effect = [
        make_response(
            make_payload(put_count=1001)
        ),
        make_response(
            make_fresh_payload()
        ),
    ]

    first = client.get(OPPORTUNITY_ENDPOINT)

    assert first.status_code == 422
    assert "Retry-After" not in first.headers

    with controller.acquire():
        pass

    second = client.get(OPPORTUNITY_ENDPOINT)

    assert second.status_code == 200

    data = second.json()

    assert data["contract_count"] == 0
    assert data["candidate_count"] == 0
    assert data["returned_count"] == 0

    assert brokerage.get_option_chain.call_count == 2
