from __future__ import annotations

import os
from functools import lru_cache
from typing import Any
from urllib.error import URLError

import jwt
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)
from jwt import PyJWKClient
from jwt.exceptions import (
    PyJWKClientConnectionError,
    PyJWKClientError,
)

load_dotenv()

bearer_scheme = HTTPBearer(auto_error=False)


def _auth_settings() -> tuple[str, str, str]:
    """Load and validate the required Authentik configuration."""
    issuer = os.getenv("AUTHENTIK_ISSUER", "").strip()
    audience = os.getenv("AUTHENTIK_AUDIENCE", "").strip()
    jwks_url = os.getenv("AUTHENTIK_JWKS_URL", "").strip()

    if not issuer or not audience or not jwks_url:
        raise RuntimeError(
            "Authentik authentication settings are incomplete"
        )

    if not issuer.startswith("https://"):
        raise RuntimeError("Authentik issuer must use HTTPS")

    if not jwks_url.startswith("https://"):
        raise RuntimeError("Authentik JWKS URL must use HTTPS")

    return issuer, audience, jwks_url


@lru_cache(maxsize=4)
def _get_jwks_client(jwks_url: str) -> PyJWKClient:
    """Create a cached JWKS client for the configured provider."""
    return PyJWKClient(
        jwks_url,
        cache_jwk_set=True,
        lifespan=300,
        timeout=5,
        headers={"User-Agent": "Mozilla/5.0"},
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        bearer_scheme
    ),
    request: Request = None,
) -> dict[str, Any]:
    """
    Validate an Authentik access token and return its verified claims.

    Only RS256 tokens from the configured issuer and audience are accepted.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail="Bearer authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # The code exchange validates the provider JWT directly before registering it.
    if request is not None and request.scope.get("pxmxt.hosted"):
        from app.api.routes.signin import from_exchange
        if not from_exchange(request.headers.getlist("authorization")):
            raise HTTPException(401, "Dashboard sign-in required",
                                headers={"WWW-Authenticate": "Bearer"})

    try:
        issuer, audience, jwks_url = _auth_settings()
    except RuntimeError:
        raise HTTPException(
            status_code=503,
            detail="Authentication service is not configured",
        ) from None

    token = credentials.credentials

    try:
        signing_key = _get_jwks_client(
            jwks_url
        ).get_signing_key_from_jwt(token)

    except PyJWKClientConnectionError:
        raise HTTPException(
            status_code=503,
            detail="Unable to reach the authentication key service",
        ) from None

    except (
        PyJWKClientError,
        jwt.InvalidTokenError,
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    except (URLError, OSError, TimeoutError):
        raise HTTPException(
            status_code=503,
            detail="Unable to reach the authentication key service",
        ) from None

    try:
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=issuer,
            audience=audience,
            options={
                "require": ["exp", "iss", "aud", "sub"],
            },
        )

    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=401,
            detail="Invalid access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    return claims
