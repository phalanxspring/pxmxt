"""Verify failed authentication cannot be silently reloaded."""

import pytest

from app.data.providers.schwab import (
    SchwabMarketDataProvider,
)
from app.data.providers.schwab_auth import (
    SchwabAuthError,
    clear_schwab_client_cache,
    get_schwab_client,
)
from app.data.providers import schwab_auth

from tests.test_schwab_oauth_persistence_integration import (
    oauth_integration,
    install_failing_writer,
)


def trigger_persistence_failure(
    oauth_integration,
    monkeypatch,
):
    client, _, server, settings, original = (
        oauth_integration
    )

    writer = install_failing_writer(monkeypatch)

    provider = SchwabMarketDataProvider(client)

    with pytest.raises(
        SchwabAuthError,
        match="Synthetic token persistence failure",
    ):
        provider.get_underlying_quote("SPY")

    assert server.refresh_count == 1
    assert server.quote_count == 0

    writer.assert_called_once()

    assert (
        schwab_auth._read_token(settings)
        == original
    )

    return provider


def test_cache_clear_cannot_bypass_failed_persistence(
    oauth_integration,
    monkeypatch,
):
    trigger_persistence_failure(
        oauth_integration,
        monkeypatch,
    )

    clear_schwab_client_cache()

    with pytest.raises(SchwabAuthError):
        get_schwab_client()


def test_repeated_cache_clear_cannot_restore_authentication(
    oauth_integration,
    monkeypatch,
):
    trigger_persistence_failure(
        oauth_integration,
        monkeypatch,
    )

    for _ in range(3):
        clear_schwab_client_cache()

        with pytest.raises(SchwabAuthError):
            get_schwab_client()


def test_settings_change_cannot_bypass_failed_persistence(
    oauth_integration,
    monkeypatch,
):
    trigger_persistence_failure(
        oauth_integration,
        monkeypatch,
    )

    monkeypatch.setenv(
        "SCHWAB_APP_SECRET",
        "synthetic-replacement-secret",
    )

    with pytest.raises(SchwabAuthError):
        get_schwab_client()


def test_retired_provider_remains_blocked(
    oauth_integration,
    monkeypatch,
):
    provider = trigger_persistence_failure(
        oauth_integration,
        monkeypatch,
    )

    clear_schwab_client_cache()

    with pytest.raises(SchwabAuthError):
        provider.get_underlying_quote("SPY")


def test_failed_credentials_remain_unchanged(
    oauth_integration,
    monkeypatch,
):
    _, _, server, settings, original = (
        oauth_integration
    )

    trigger_persistence_failure(
        oauth_integration,
        monkeypatch,
    )

    clear_schwab_client_cache()

    assert (
        schwab_auth._read_token(settings)
        == original
    )

    assert server.refresh_count == 1
    assert server.quote_count == 0
