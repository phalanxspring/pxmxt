"""Strict validation of Schwab OAuth credential envelopes."""

from time import time
from typing import Any

from app.data.providers.schwab_auth_state import (
    SchwabAuthError,
)


MINIMUM_INITIAL_VALIDITY_SECONDS = 300
MAXIMUM_INITIAL_LIFETIME_SECONDS = 3600


def _reject(field: str) -> None:
    """Reject invalid credentials without exposing their values."""

    raise SchwabAuthError(
        f"Invalid Schwab credential field: {field}."
    )


def _positive_integer(
    value: Any,
    field: str,
) -> int:
    """Require a positive integer without implicit coercion."""

    if type(value) is not int or value <= 0:
        _reject(field)

    return value


def _credential_string(
    value: Any,
    field: str,
) -> str:
    """Require a nonempty, printable ASCII credential."""

    if not isinstance(value, str) or not value:
        _reject(field)

    if any(
        not 33 <= ord(character) <= 126
        for character in value
    ):
        _reject(field)

    return value


def validate_stored_credentials(
    payload: Any,
) -> None:
    """Validate persisted credentials before SDK initialization."""

    if not isinstance(payload, dict):
        _reject("envelope")

    creation_timestamp = _positive_integer(
        payload.get("creation_timestamp"),
        "creation_timestamp",
    )

    if creation_timestamp > int(time()):
        _reject("creation_timestamp")

    token = payload.get("token")

    if not isinstance(token, dict):
        _reject("token")

    _credential_string(
        token.get("access_token"),
        "access_token",
    )

    _credential_string(
        token.get("refresh_token"),
        "refresh_token",
    )

    token_type = token.get("token_type")

    if (
        not isinstance(token_type, str)
        or token_type.lower() != "bearer"
    ):
        _reject("token_type")

    expires_at = _positive_integer(
        token.get("expires_at"),
        "expires_at",
    )

    if expires_at <= creation_timestamp:
        _reject("expires_at")

    if "expires_in" in token:
        _positive_integer(
            token["expires_in"],
            "expires_in",
        )


def validate_initial_credentials(
    payload: Any,
) -> None:
    """Validate newly issued credentials before persistence."""

    validate_stored_credentials(payload)

    token = payload["token"]

    lifetime = _positive_integer(
        token.get("expires_in"),
        "expires_in",
    )

    if lifetime > MAXIMUM_INITIAL_LIFETIME_SECONDS:
        _reject("expires_in")

    remaining = token["expires_at"] - time()

    if remaining <= MINIMUM_INITIAL_VALIDITY_SECONDS:
        _reject("expires_at")

    if remaining > lifetime:
        _reject("expires_at")
