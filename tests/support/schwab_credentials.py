"""Synthetic Schwab credentials for offline authentication tests."""

from time import time
from typing import Any


def make_schwab_credentials(
    *,
    access_token: str = "synthetic-access-token",
    refresh_token: str = "synthetic-refresh-token",
    expired: bool = False,
) -> dict[str, Any]:
    """Construct a valid SDK-compatible credential envelope."""

    now = int(time())

    return {
        "creation_timestamp": now - 7200,
        "token": {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "Bearer",
            "expires_in": 1800,
            "expires_at": (
                now - 3600
                if expired
                else now + 1800
            ),
        },
    }
