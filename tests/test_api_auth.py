from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.api import auth


ISSUER = (
    "https://auth.nasdaq.it.com/"
    "application/o/trading-platform-api/"
)
AUDIENCE = "test-trading-platform-client"
JWKS_URL = ISSUER + "jwks/"


@pytest.fixture
def signing_keys():
    private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )
    return private_key, private_key.public_key()


@pytest.fixture(autouse=True)
def auth_environment(monkeypatch):
    monkeypatch.setenv("AUTHENTIK_ISSUER", ISSUER)
    monkeypatch.setenv("AUTHENTIK_AUDIENCE", AUDIENCE)
    monkeypatch.setenv("AUTHENTIK_JWKS_URL", JWKS_URL)

    yield


class FakeJwksClient:
    def __init__(self, public_key):
        self.public_key = public_key

    def get_signing_key_from_jwt(self, token):
        return SimpleNamespace(key=self.public_key)


def make_token(
    private_key,
    *,
    issuer=ISSUER,
    audience=AUDIENCE,
    expiration=None,
    subject="test-user",
):
    now = datetime.now(timezone.utc)

    payload = {
        "iss": issuer,
        "aud": audience,
        "sub": subject,
        "iat": now,
        "exp": expiration or now + timedelta(minutes=5),
    }

    return jwt.encode(
        payload,
        private_key,
        algorithm="RS256",
        headers={"kid": "test-signing-key"},
    )


def credentials(token):
    return HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=token,
    )


def test_valid_token_returns_verified_claims(
    monkeypatch,
    signing_keys,
):
    private_key, public_key = signing_keys

    monkeypatch.setattr(
        auth,
        "_get_jwks_client",
        lambda url: FakeJwksClient(public_key),
    )

    token = make_token(private_key)

    claims = auth.get_current_user(credentials(token))

    assert claims["sub"] == "test-user"
    assert claims["iss"] == ISSUER
    assert claims["aud"] == AUDIENCE


def test_missing_credentials_returns_401():
    with pytest.raises(HTTPException) as exc:
        auth.get_current_user(None)

    assert exc.value.status_code == 401
    assert exc.value.headers["WWW-Authenticate"] == "Bearer"


def test_wrong_issuer_is_rejected(
    monkeypatch,
    signing_keys,
):
    private_key, public_key = signing_keys

    monkeypatch.setattr(
        auth,
        "_get_jwks_client",
        lambda url: FakeJwksClient(public_key),
    )

    token = make_token(
        private_key,
        issuer="https://wrong.example/",
    )

    with pytest.raises(HTTPException) as exc:
        auth.get_current_user(credentials(token))

    assert exc.value.status_code == 401


def test_wrong_audience_is_rejected(
    monkeypatch,
    signing_keys,
):
    private_key, public_key = signing_keys

    monkeypatch.setattr(
        auth,
        "_get_jwks_client",
        lambda url: FakeJwksClient(public_key),
    )

    token = make_token(
        private_key,
        audience="wrong-client",
    )

    with pytest.raises(HTTPException) as exc:
        auth.get_current_user(credentials(token))

    assert exc.value.status_code == 401


def test_expired_token_is_rejected(
    monkeypatch,
    signing_keys,
):
    private_key, public_key = signing_keys

    monkeypatch.setattr(
        auth,
        "_get_jwks_client",
        lambda url: FakeJwksClient(public_key),
    )

    token = make_token(
        private_key,
        expiration=datetime.now(timezone.utc) - timedelta(minutes=1),
    )

    with pytest.raises(HTTPException) as exc:
        auth.get_current_user(credentials(token))

    assert exc.value.status_code == 401


def test_invalid_signature_is_rejected(
    monkeypatch,
    signing_keys,
):
    private_key, public_key = signing_keys

    other_private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    monkeypatch.setattr(
        auth,
        "_get_jwks_client",
        lambda url: FakeJwksClient(public_key),
    )

    token = make_token(other_private_key)

    with pytest.raises(HTTPException) as exc:
        auth.get_current_user(credentials(token))

    assert exc.value.status_code == 401


def test_missing_auth_configuration_fails_closed(
    monkeypatch,
    signing_keys,
):
    private_key, public_key = signing_keys

    monkeypatch.delenv("AUTHENTIK_AUDIENCE")

    monkeypatch.setattr(
        auth,
        "_get_jwks_client",
        lambda url: FakeJwksClient(public_key),
    )

    token = make_token(private_key)

    with pytest.raises(HTTPException) as exc:
        auth.get_current_user(credentials(token))

    assert exc.value.status_code == 503
