"""Verify fail-closed recovery after uncertain OAuth refreshes."""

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


def recovery_path(settings):
    return settings.token_path.with_name(
        settings.token_path.name + ".recovery"
    )


FAILURE_CASES = (
    "connect_error",
    "connect_timeout",
    "read_timeout",
    "read_error",
    "http_500",
    "http_503",
    "invalid_grant",
    "malformed_json",
    "empty_response",
    "missing_access_token",
    "empty_access_token",
    "null_access_token",
    "invalid_access_token_type",
)


def failed_refresh_response(request, failure):
    """Return a synthetic failure from the OAuth endpoint."""

    if failure == "connect_error":
        raise httpx2.ConnectError(
            "Synthetic connection failure.",
            request=request,
        )

    if failure == "connect_timeout":
        raise httpx2.ConnectTimeout(
            "Synthetic connection timeout.",
            request=request,
        )

    if failure == "read_timeout":
        raise httpx2.ReadTimeout(
            "Synthetic read timeout.",
            request=request,
        )

    if failure == "read_error":
        raise httpx2.ReadError(
            "Synthetic read failure.",
            request=request,
        )

    if failure == "http_500":
        return httpx2.Response(
            500,
            text="Synthetic server failure.",
        )

    if failure == "http_503":
        return httpx2.Response(
            503,
            json={
                "error": "temporarily_unavailable",
            },
        )

    if failure == "invalid_grant":
        return httpx2.Response(
            400,
            json={
                "error": "invalid_grant",
                "error_description": (
                    "Synthetic refresh rejection."
                ),
            },
        )

    if failure == "malformed_json":
        return httpx2.Response(
            200,
            content=b'{"access_token":',
            headers={
                "Content-Type": "application/json",
            },
        )

    if failure == "empty_response":
        return httpx2.Response(
            200,
            content=b"",
        )

    payload = {
        "token_type": "Bearer",
        "expires_in": 1800,
        "refresh_token": "synthetic-refresh-token",
    }

    if failure == "missing_access_token":
        pass

    elif failure == "empty_access_token":
        payload["access_token"] = ""

    elif failure == "null_access_token":
        payload["access_token"] = None

    elif failure == "invalid_access_token_type":
        payload["access_token"] = 12345

    else:
        raise AssertionError(
            "Unknown synthetic failure case."
        )

    return httpx2.Response(
        200,
        json=payload,
    )


@pytest.mark.parametrize("failure", FAILURE_CASES)
def test_failed_refresh_requires_durable_recovery(
    oauth_integration,
    monkeypatch,
    failure,
):
    (
        client,
        session,
        server,
        settings,
        original_token,
    ) = oauth_integration

    marker = recovery_path(settings)

    assert not marker.exists()

    def failed_refresh(request):
        with server.state_lock:
            server.refresh_count += 1
            server.events.append("refresh")

        assert marker.is_file()
        assert marker.read_bytes() == b""

        return failed_refresh_response(
            request,
            failure,
        )

    monkeypatch.setattr(
        server,
        "refresh",
        failed_refresh,
    )

    original_writer = schwab_auth._write_token

    writer = Mock(
        wraps=original_writer,
    )

    monkeypatch.setattr(
        schwab_auth,
        "_write_token",
        writer,
    )

    provider = SchwabMarketDataProvider(client)

    with pytest.raises(Exception):
        provider.get_underlying_quote("SPY")

    # No uncertain credentials may be persisted.
    assert marker.is_file()

    assert (
        schwab_auth._read_token(settings)
        == original_token
    )

    writer.assert_not_called()

    # No market-data request may follow the failure.
    assert server.refresh_count == 1
    assert server.quote_count == 0

    # Existing clients must remain blocked.
    for _ in range(3):
        with pytest.raises(SchwabAuthError):
            provider.get_underlying_quote("SPY")

    with pytest.raises(SchwabAuthError):
        get_schwab_client()

    # Clearing the cache must not bypass recovery.
    clear_schwab_client_cache()

    assert marker.is_file()

    factory = Mock(
        side_effect=AssertionError(
            "SDK initialization must not occur."
        )
    )

    monkeypatch.setattr(
        "schwab.auth.client_from_access_functions",
        factory,
    )

    with pytest.raises(SchwabAuthError):
        get_schwab_client()

    factory.assert_not_called()

    assert server.refresh_count == 1
    assert server.quote_count == 0

    assert (
        schwab_auth._read_token(settings)
        == original_token
    )
