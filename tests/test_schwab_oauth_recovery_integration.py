"""Verify durable recovery protection around actual OAuth refreshes."""

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from app.data.providers import schwab_auth
from app.data.providers.schwab import SchwabMarketDataProvider
from app.data.providers.schwab_auth import (
    SchwabAuthError,
    clear_schwab_client_cache,
    get_schwab_client,
)
from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
)
from app.data.providers.schwab_token_recovery import (
    SchwabTokenRecovery,
    SchwabTokenRecoveryError,
)

from tests.test_schwab_oauth_persistence_integration import (
    oauth_integration,
    install_failing_writer,
)
from tests.test_schwab_oauth_concurrency import (
    assert_valid_quote,
)


def recovery_path(settings):
    return settings.token_path.with_name(
        settings.token_path.name + ".recovery"
    )


def test_marker_exists_before_refresh_response(
    oauth_integration,
):
    client, _, server, settings, _ = oauth_integration

    marker = recovery_path(settings)

    assert not marker.exists()

    server.block_refresh = True

    provider = SchwabMarketDataProvider(client)

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(
            provider.get_underlying_quote,
            "SPY",
        )

        try:
            assert server.refresh_started.wait(timeout=3)

            assert marker.is_file()
            assert marker.read_bytes() == b""

        finally:
            server.refresh_release.set()

        quote = future.result(timeout=5)

    assert_valid_quote(quote)
    assert not marker.exists()


def test_marker_exists_during_token_persistence(
    oauth_integration,
    monkeypatch,
):
    client, _, server, settings, _ = oauth_integration

    marker = recovery_path(settings)

    original_writer = schwab_auth._write_token

    def observed_writer(settings, token):
        assert marker.is_file()

        original_writer(settings, token)

        assert marker.is_file()

    monkeypatch.setattr(
        schwab_auth,
        "_write_token",
        observed_writer,
    )

    provider = SchwabMarketDataProvider(client)

    quote = provider.get_underlying_quote("SPY")

    assert_valid_quote(quote)

    assert server.refresh_count == 1
    assert not marker.exists()


def test_successful_refresh_clears_marker(
    oauth_integration,
):
    client, _, server, settings, _ = oauth_integration

    provider = SchwabMarketDataProvider(client)

    assert_valid_quote(
        provider.get_underlying_quote("SPY")
    )

    assert not recovery_path(settings).exists()

    assert_valid_quote(
        provider.get_underlying_quote("SPY")
    )

    assert server.refresh_count == 1
    assert server.quote_count == 2


def test_failed_persistence_retains_marker(
    oauth_integration,
    monkeypatch,
):
    client, _, server, settings, original = (
        oauth_integration
    )

    writer = install_failing_writer(monkeypatch)

    provider = SchwabMarketDataProvider(client)

    with pytest.raises(SchwabAuthError):
        provider.get_underlying_quote("SPY")

    assert recovery_path(settings).is_file()

    assert schwab_auth._read_token(settings) == original

    assert server.refresh_count == 1
    assert server.quote_count == 0

    writer.assert_called_once()


def test_failed_refresh_marker_survives_cache_clear(
    oauth_integration,
    monkeypatch,
):
    client, _, server, settings, _ = oauth_integration

    install_failing_writer(monkeypatch)

    provider = SchwabMarketDataProvider(client)

    with pytest.raises(SchwabAuthError):
        provider.get_underlying_quote("SPY")

    clear_schwab_client_cache()

    assert recovery_path(settings).is_file()

    with pytest.raises(SchwabAuthError):
        get_schwab_client()

    assert server.refresh_count == 1
    assert server.quote_count == 0


def test_existing_marker_blocks_client_initialization(
    oauth_integration,
    monkeypatch,
):
    _, _, _, settings, _ = oauth_integration

    clear_schwab_client_cache()

    with SchwabTokenOwnership(
        settings.token_path
    ) as ownership:
        recovery = SchwabTokenRecovery(ownership)
        recovery.begin()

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

    assert recovery_path(settings).exists()


def test_marker_creation_failure_prevents_refresh(
    oauth_integration,
    monkeypatch,
):
    client, _, server, _, _ = oauth_integration

    begin = Mock(
        side_effect=SchwabTokenRecoveryError(
            "Synthetic recovery marker failure."
        )
    )

    monkeypatch.setattr(
        SchwabTokenRecovery,
        "begin",
        begin,
    )

    provider = SchwabMarketDataProvider(client)

    with pytest.raises(SchwabAuthError):
        provider.get_underlying_quote("SPY")

    assert server.refresh_count == 0
    assert server.quote_count == 0

    begin.assert_called_once()


def test_normal_requests_do_not_create_recovery_marker(
    oauth_integration,
    monkeypatch,
):
    client, _, server, settings, _ = oauth_integration

    provider = SchwabMarketDataProvider(client)

    assert_valid_quote(
        provider.get_underlying_quote("SPY")
    )

    begin = Mock(
        side_effect=AssertionError(
            "Normal requests must not begin recovery."
        )
    )

    monkeypatch.setattr(
        SchwabTokenRecovery,
        "begin",
        begin,
    )

    for _ in range(3):
        assert_valid_quote(
            provider.get_underlying_quote("SPY")
        )

    begin.assert_not_called()

    assert not recovery_path(settings).exists()
    assert server.refresh_count == 1
    assert server.quote_count == 4
