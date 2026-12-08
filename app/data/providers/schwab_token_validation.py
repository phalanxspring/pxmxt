"""Validate Schwab OAuth refresh responses before accepting credentials."""

from __future__ import annotations

import math
from time import time
from typing import Any

from app.data.providers.schwab_auth_state import (
    SchwabAuthError,
)


MAX_EXPIRATION_CLOCK_SKEW_SECONDS = 30


class SchwabTokenValidationError(SchwabAuthError):
    """Raised when an OAuth token response is invalid."""


def _validate_token_string(
    value: Any,
    field_name: str,
) -> None:
    """Require a nonempty token without whitespace."""

    if (
        not isinstance(value, str)
        or not value
        or any(
            character.isspace()
            or ord(character) < 32
            or ord(character) == 127
            for character in value
        )
    ):
        raise SchwabTokenValidationError(
            f"Invalid OAuth {field_name}."
        )


def _validate_positive_integer(
    value: Any,
    field_name: str,
) -> int:
    """Require a finite, positive, whole-number value."""

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
    ):
        raise SchwabTokenValidationError(
            f"Invalid OAuth {field_name}."
        )

    try:
        valid = (
            math.isfinite(value)
            and value > 0
            and value == int(value)
        )

    except (OverflowError, ValueError):
        valid = False

    if not valid:
        raise SchwabTokenValidationError(
            f"Invalid OAuth {field_name}."
        )

    return int(value)


def _validate_expiration(
    payload: dict[str, Any],
) -> None:
    """Validate lifetime and optional absolute expiration."""

    expires_in = _validate_positive_integer(
        payload.get("expires_in"),
        "token lifetime",
    )

    if "expires_at" not in payload:
        return

    expires_at = _validate_positive_integer(
        payload["expires_at"],
        "expiration timestamp",
    )

    now = int(time())

    if expires_at <= now:
        raise SchwabTokenValidationError(
            "OAuth refresh returned an expired token."
        )

    expected_expiration = now + expires_in

    difference = abs(
        expires_at - expected_expiration
    )

    if difference > MAX_EXPIRATION_CLOCK_SKEW_SECONDS:
        raise SchwabTokenValidationError(
            "OAuth expiration timestamp contradicts "
            "the advertised token lifetime."
        )


def validate_refresh_response(response: Any) -> None:
    """Reject invalid refresh responses before SDK token mutation."""

    if response.status_code != 200:
        raise SchwabTokenValidationError(
            "OAuth refresh returned an unsuccessful HTTP status."
        )

    try:
        payload = response.json()

    except (ValueError, TypeError) as exc:
        raise SchwabTokenValidationError(
            "OAuth refresh returned invalid JSON."
        ) from exc

    if not isinstance(payload, dict):
        raise SchwabTokenValidationError(
            "OAuth refresh response must be a JSON object."
        )

    if "error" in payload:
        raise SchwabTokenValidationError(
            "OAuth refresh was rejected."
        )

    _validate_token_string(
        payload.get("access_token"),
        "access token",
    )

    token_type = payload.get("token_type")

    if (
        not isinstance(token_type, str)
        or token_type.lower() != "bearer"
    ):
        raise SchwabTokenValidationError(
            "Invalid OAuth token type."
        )

    if "refresh_token" in payload:
        _validate_token_string(
            payload["refresh_token"],
            "refresh token",
        )

    _validate_expiration(payload)
