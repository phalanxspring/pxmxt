"""Verify OAuth credential validation and refresh-token rotation."""

from time import time
from unittest.mock import Mock

import httpx2
import pytest

from app.data.providers import schwab_auth
from app.data.providers.schwab import SchwabMarketDataProvider
from app.data.providers.schwab_auth import (
    SchwabAuthError,
    clear_schwab_client_cache,
    get_schwab_client,
)

from tests.test_schwab_oauth_persistence_integration import (
    oauth_integration,
)
from tests.test_schwab_oauth_concurrency import (
    assert_valid_quote,
    NEW_ACCESS_TOKEN,
    REFRESH_TOKEN,
)


MISSING = object()
ROTATED_REFRESH_TOKEN = "synthetic-rotated-refresh-token"


def recovery_path(settings):
    return settings.token_path.with_name(
        settings.token_path.name + ".recovery"
    )


def valid_payload():
    return {
        "access_token": NEW_ACCESS_TOKEN,
        "refresh_token": REFRESH_TOKEN,
        "token_type": "Bearer",
        "expires_in": 1800,
    }


def install_refresh_response(
    monkeypatch,
    server,
    payload,
):
    """Replace the simulated refresh endpoint."""

    def refresh(request):
        with server.state_lock:
            server.refresh_count += 1
            server.events.append("refresh")

        return httpx2.Response(
            200,
            json=payload,
        )

    monkeypatch.setattr(
        server,
        "refresh",
        refresh,
    )


INVALID_CREDENTIALS = (
    ("access_token", " "),
    ("access_token", "invalid token"),
    ("access_token", "invalid\ttoken"),
    ("access_token", "invalid\ntoken"),
    ("access_token", "invalid\x00token"),
    ("access_token", "invalid\x7ftoken"),

    ("token_type", MISSING),
    ("token_type", None),
    ("token_type", ""),
    ("token_type", "Basic"),
    ("token_type", "MAC"),
    ("token_type", 123),
    ("token_type", True),

    ("refresh_token", None),
    ("refresh_token", ""),
    ("refresh_token", " "),
    ("refresh_token", "invalid token"),
    ("refresh_token", "invalid\ntoken"),
    ("refresh_token", 123),
    ("refresh_token", True),
    ("refresh_token", []),
    ("refresh_token", {}),

    ("expires_in", MISSING),
    ("expires_in", None),
    ("expires_in", True),
    ("expires_in", False),
    ("expires_in", 0),
    ("expires_in", -1),
    ("expires_in", -1800),
    ("expires_in", "1800"),
    ("expires_in", "invalid"),
    ("expires_in", []),
    ("expires_in", {}),
    ("expires_in", 0.5),
    ("expires_in", 1800.5),

    ("expires_at", None),
    ("expires_at", True),
    ("expires_at", False),
    ("expires_at", 0),
    ("expires_at", -1),
    ("expires_at", "invalid"),
    ("expires_at", "9999999999"),
    ("expires_at", []),
    ("expires_at", {}),
)


@pytest.mark.parametrize(
    ("field", "value"),
    INVALID_CREDENTIALS,
)
def test_invalid_credentials_preserve_original_state(
    oauth_integration,
    monkeypatch,
    field,
    value,
):
    (
        client,
        session,
        server,
        settings,
        original_token,
    ) = oauth_integration

    original_session_token = dict(session.token)

    payload = valid_payload()

    if value is MISSING:
        payload.pop(field, None)
    else:
        payload[field] = value

    install_refresh_response(
        monkeypatch,
        server,
        payload,
    )

    writer = Mock(
        wraps=schwab_auth._write_token,
    )

    monkeypatch.setattr(
        schwab_auth,
        "_write_token",
        writer,
    )

    provider = SchwabMarketDataProvider(client)

    with pytest.raises(SchwabAuthError):
        provider.get_underlying_quote("SPY")

    assert recovery_path(settings).is_file()

    assert dict(session.token) == original_session_token

    assert (
        schwab_auth._read_token(settings)
        == original_token
    )

    writer.assert_not_called()

    assert server.refresh_count == 1
    assert server.quote_count == 0

    with pytest.raises(SchwabAuthError):
        provider.get_underlying_quote("SPY")

    with pytest.raises(SchwabAuthError):
        get_schwab_client()

    clear_schwab_client_cache()

    with pytest.raises(SchwabAuthError):
        get_schwab_client()

    assert server.refresh_count == 1
    assert server.quote_count == 0


@pytest.mark.parametrize(
    "offset",
    [
        -3600,
        -1,
        0,
        60,
        86400,
        31536000,
    ],
)
def test_contradictory_expiration_is_rejected(
    oauth_integration,
    monkeypatch,
    offset,
):
    (
        client,
        session,
        server,
        settings,
        original_token,
    ) = oauth_integration

    original_session_token = dict(session.token)

    payload = valid_payload()
    payload["expires_at"] = int(time()) + offset

    install_refresh_response(
        monkeypatch,
        server,
        payload,
    )

    provider = SchwabMarketDataProvider(client)

    with pytest.raises(SchwabAuthError):
        provider.get_underlying_quote("SPY")

    assert recovery_path(settings).is_file()

    assert dict(session.token) == original_session_token

    assert (
        schwab_auth._read_token(settings)
        == original_token
    )

    assert server.refresh_count == 1
    assert server.quote_count == 0


@pytest.mark.parametrize(
    "refresh_mode",
    [
        "unchanged",
        "rotated",
        "omitted",
    ],
)
@pytest.mark.parametrize(
    "explicit_expiration",
    [False, True],
)
def test_valid_credentials_are_persisted(
    oauth_integration,
    monkeypatch,
    refresh_mode,
    explicit_expiration,
):
    (
        client,
        session,
        server,
        settings,
        original_token,
    ) = oauth_integration

    payload = valid_payload()

    expected_refresh_token = REFRESH_TOKEN

    if refresh_mode == "rotated":
        expected_refresh_token = ROTATED_REFRESH_TOKEN

        payload["refresh_token"] = (
            ROTATED_REFRESH_TOKEN
        )

    elif refresh_mode == "omitted":
        payload.pop("refresh_token")

    if explicit_expiration:
        payload["expires_at"] = int(time()) + 1800

    install_refresh_response(
        monkeypatch,
        server,
        payload,
    )

    provider = SchwabMarketDataProvider(client)

    for _ in range(2):
        assert_valid_quote(
            provider.get_underlying_quote("SPY")
        )

    assert not recovery_path(settings).exists()

    assert server.refresh_count == 1
    assert server.quote_count == 2

    assert (
        session.token["access_token"]
        == NEW_ACCESS_TOKEN
    )

    assert (
        session.token["refresh_token"]
        == expected_refresh_token
    )

    persisted = schwab_auth._read_token(settings)

    assert (
        persisted["creation_timestamp"]
        == original_token["creation_timestamp"]
    )

    assert (
        persisted["token"]["access_token"]
        == NEW_ACCESS_TOKEN
    )

    assert (
        persisted["token"]["refresh_token"]
        == expected_refresh_token
    )

    assert (
        persisted["token"]["expires_at"]
        == session.token["expires_at"]
    )

    assert server.authorization_headers == [
        f"Bearer {NEW_ACCESS_TOKEN}",
        f"Bearer {NEW_ACCESS_TOKEN}",
    ]
