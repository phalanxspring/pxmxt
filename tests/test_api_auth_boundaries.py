from __future__ import annotations

from unittest.mock import Mock
from urllib.error import URLError

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient
from jwt import PyJWKClient
from jwt.exceptions import (
    PyJWKClientConnectionError,
    PyJWKClientError,
)

from app.api import auth
from app.data.services import factory
from app.main import app


ISSUER = "https://issuer.example/"
AUDIENCE = "test-trading-platform-client"
JWKS_URL = ISSUER + "jwks/"


MALFORMED_TOKENS = (
    "invalid-test-token",
    "abc.def",
    "abc.def.ghi",
    "e30.e30.invalid",
    "bm90LWpzb24.e30.invalid",
    "eyJhbGciOiJSUzI1NiJ9.bm90LWpzb24.invalid",
)


@pytest.fixture(autouse=True)
def auth_environment(monkeypatch):
    monkeypatch.setenv("AUTHENTIK_ISSUER", ISSUER)
    monkeypatch.setenv("AUTHENTIK_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("AUTHENTIK_JWKS_URL", JWKS_URL)


@pytest.fixture
def real_jwks_client(monkeypatch):
    """Exercise actual JWT parsing without external requests."""

    client = PyJWKClient(JWKS_URL)

    fetch = Mock(
        side_effect=AssertionError(
            "Malformed token triggered a JWKS network request."
        )
    )

    monkeypatch.setattr(client, "fetch_data", fetch)

    monkeypatch.setattr(
        auth,
        "_get_jwks_client",
        lambda url: client,
    )

    return client, fetch


def credentials(token):
    return HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=token,
    )


@pytest.mark.parametrize("token", MALFORMED_TOKENS)
def test_malformed_token_returns_401(
    token,
    real_jwks_client,
):
    _, fetch = real_jwks_client

    with pytest.raises(HTTPException) as exc:
        auth.get_current_user(credentials(token))

    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid access token"
    assert exc.value.headers == {
        "WWW-Authenticate": "Bearer"
    }

    fetch.assert_not_called()


@pytest.mark.parametrize(
    "endpoint",
    (
        "/api/v1/alerts",
        "/api/v1/alerts/history",
        "/api/v1/alerts/1",
        "/api/v1/market-data/quotes/SPY",
        "/api/v1/market-data/option-chains/SPY",
        "/api/v1/market-data/history/SPY"
        "?start_date=2026-12-01&end_date=2026-12-06",
        "/api/v1/opportunities/SPY",
    ),
)
def test_protected_endpoint_rejects_malformed_token(
    endpoint,
    monkeypatch,
    real_jwks_client,
):
    _, fetch = real_jwks_client

    provider_factory = Mock(
        side_effect=AssertionError(
            "Unauthorized request reached provider factory."
        )
    )

    monkeypatch.setattr(
        factory,
        "create_market_data_service",
        provider_factory,
    )

    with TestClient(
        app,
        raise_server_exceptions=False,
    ) as client:
        response = client.get(
            endpoint,
            headers={
                "Authorization": "Bearer invalid-test-token"
            },
        )

    assert response.status_code == 401
    assert response.json() == {
        "detail": "Invalid access token"
    }
    assert response.headers["www-authenticate"] == "Bearer"

    fetch.assert_not_called()
    provider_factory.assert_not_called()


@pytest.mark.parametrize(
    "error",
    (
        PyJWKClientConnectionError("Sensitive connection detail"),
        URLError("Sensitive network detail"),
        OSError("Sensitive operating system detail"),
        TimeoutError("Sensitive timeout detail"),
    ),
)
def test_key_service_failure_returns_503(
    error,
    monkeypatch,
):
    client = Mock()
    client.get_signing_key_from_jwt.side_effect = error

    monkeypatch.setattr(
        auth,
        "_get_jwks_client",
        lambda url: client,
    )

    with pytest.raises(HTTPException) as exc:
        auth.get_current_user(credentials("test-token"))

    assert exc.value.status_code == 503
    assert exc.value.detail == (
        "Unable to reach the authentication key service"
    )


def test_unknown_signing_key_returns_401(monkeypatch):
    client = Mock()

    client.get_signing_key_from_jwt.side_effect = (
        PyJWKClientError("Sensitive signing-key detail")
    )

    monkeypatch.setattr(
        auth,
        "_get_jwks_client",
        lambda url: client,
    )

    with pytest.raises(HTTPException) as exc:
        auth.get_current_user(credentials("test-token"))

    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid access token"
    assert exc.value.headers == {
        "WWW-Authenticate": "Bearer"
    }
