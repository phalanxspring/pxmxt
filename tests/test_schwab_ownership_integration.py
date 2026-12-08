"""Regression tests for authenticated Schwab token ownership."""

from unittest.mock import Mock

import pytest

from tests.support.schwab_credentials import (
    make_schwab_credentials,
)

from app.data.providers import schwab_auth
from app.data.providers.schwab import SchwabMarketDataProvider
from app.data.providers.schwab_auth import (
    SchwabAuthError,
    SchwabOAuthSettings,
    clear_schwab_client_cache,
    get_schwab_client,
    login_schwab,
)
from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
    SchwabTokenOwnershipError,
)


@pytest.fixture
def ownership_environment(monkeypatch, tmp_path):
    token_path = (
        tmp_path / "private" / "schwab-token.json"
    )

    monkeypatch.setenv(
        "SCHWAB_API_KEY", "synthetic-api-key"
    )
    monkeypatch.setenv(
        "SCHWAB_APP_SECRET", "synthetic-app-secret"
    )
    monkeypatch.setenv(
        "SCHWAB_CALLBACK_URL",
        "https://127.0.0.1:8182",
    )
    monkeypatch.setenv(
        "SCHWAB_TOKEN_PATH", str(token_path)
    )

    clear_schwab_client_cache()

    settings = SchwabOAuthSettings.from_environment()

    schwab_auth._write_token(
        settings,
        make_schwab_credentials(
            access_token="synthetic-token"
        ),
    )

    clients = []
    callbacks = []

    def fake_factory(
        api_key,
        app_secret,
        token_read_func,
        token_write_func,
        **kwargs,
    ):
        token_read_func()

        client = Mock()
        clients.append(client)
        callbacks.append(token_write_func)

        return client

    factory = Mock(side_effect=fake_factory)

    monkeypatch.setattr(
        "schwab.auth.client_from_access_functions",
        factory,
    )

    try:
        yield settings, factory, clients, callbacks

    finally:
        clear_schwab_client_cache()


def test_authenticated_client_retains_ownership(
    ownership_environment,
):
    settings, factory, _, _ = ownership_environment

    get_schwab_client()

    competing = SchwabTokenOwnership(
        settings.token_path
    )

    try:
        with pytest.raises(SchwabTokenOwnershipError):
            competing.acquire()

    finally:
        competing.release()

    factory.assert_called_once()


def test_competing_owner_blocks_initialization(
    ownership_environment,
):
    settings, factory, _, _ = ownership_environment

    with SchwabTokenOwnership(settings.token_path):
        with pytest.raises(SchwabAuthError):
            get_schwab_client()

        factory.assert_not_called()


def test_cached_client_reuses_ownership(
    ownership_environment,
):
    settings, factory, _, _ = ownership_environment

    first = get_schwab_client()
    second = get_schwab_client()

    assert first is second

    factory.assert_called_once()

    competing = SchwabTokenOwnership(
        settings.token_path
    )

    try:
        with pytest.raises(SchwabTokenOwnershipError):
            competing.acquire()

    finally:
        competing.release()


def test_initialization_failure_releases_ownership(
    ownership_environment,
):
    settings, factory, _, _ = ownership_environment

    factory.side_effect = RuntimeError(
        "Synthetic initialization failure."
    )

    with pytest.raises(SchwabAuthError):
        get_schwab_client()

    with SchwabTokenOwnership(
        settings.token_path
    ) as competing:
        assert competing.acquired


def test_cache_clear_releases_ownership(
    ownership_environment,
):
    settings, _, _, _ = ownership_environment

    get_schwab_client()

    clear_schwab_client_cache()

    with SchwabTokenOwnership(
        settings.token_path
    ) as competing:
        assert competing.acquired


def test_cache_clear_invalidates_existing_provider(
    ownership_environment,
):
    client = get_schwab_client()

    provider = SchwabMarketDataProvider(client)

    clear_schwab_client_cache()

    with pytest.raises(SchwabAuthError):
        provider.get_underlying_quote("SPY")

    client.get_quote.assert_not_called()


def test_cache_clear_invalidates_persistence_callback(
    ownership_environment,
):
    settings, _, _, callbacks = ownership_environment

    get_schwab_client()

    original = schwab_auth._read_token(settings)

    clear_schwab_client_cache()

    with pytest.raises(SchwabAuthError):
        callbacks[0](
            make_schwab_credentials(
                access_token="synthetic-replacement"
            )
        )

    assert schwab_auth._read_token(settings) == original


def test_cache_recreation_retires_previous_client(
    ownership_environment,
):
    settings, factory, _, _ = ownership_environment

    first = get_schwab_client()

    clear_schwab_client_cache()

    second = get_schwab_client()

    assert first is not second
    assert factory.call_count == 2

    provider = SchwabMarketDataProvider(first)

    with pytest.raises(SchwabAuthError):
        provider.get_underlying_quote("SPY")

    first.get_quote.assert_not_called()


def test_settings_change_retires_previous_client(
    ownership_environment,
    monkeypatch,
):
    first = get_schwab_client()

    monkeypatch.setenv(
        "SCHWAB_APP_SECRET",
        "synthetic-replacement-secret",
    )

    second = get_schwab_client()

    assert first is not second

    provider = SchwabMarketDataProvider(first)

    with pytest.raises(SchwabAuthError):
        provider.get_underlying_quote("SPY")

    first.get_quote.assert_not_called()


def test_login_rejects_competing_owner(
    ownership_environment,
    monkeypatch,
):
    settings, _, _, _ = ownership_environment

    settings.token_path.unlink()

    login_factory = Mock(
        side_effect=RuntimeError(
            "Interactive login must not start."
        )
    )

    monkeypatch.setattr(
        "schwab.auth.client_from_login_flow",
        login_factory,
    )

    with SchwabTokenOwnership(settings.token_path):
        with pytest.raises(SchwabAuthError):
            login_schwab()

        login_factory.assert_not_called()


def test_successful_login_retains_ownership(
    ownership_environment,
    monkeypatch,
):
    settings, _, _, _ = ownership_environment

    settings.token_path.unlink()

    client = Mock()

    def fake_login(*args, **kwargs):
        kwargs["token_write_func"](
            make_schwab_credentials(
                access_token="synthetic-login-token"
            )
        )

        return client

    monkeypatch.setattr(
        "schwab.auth.client_from_login_flow",
        fake_login,
    )

    assert login_schwab() is client

    competing = SchwabTokenOwnership(
        settings.token_path
    )

    try:
        with pytest.raises(SchwabTokenOwnershipError):
            competing.acquire()

    finally:
        competing.release()


def test_failed_login_releases_ownership(
    ownership_environment,
    monkeypatch,
):
    settings, _, _, _ = ownership_environment

    settings.token_path.unlink()

    monkeypatch.setattr(
        "schwab.auth.client_from_login_flow",
        Mock(
            side_effect=RuntimeError(
                "Synthetic login failure."
            )
        ),
    )

    with pytest.raises(SchwabAuthError):
        login_schwab()

    with SchwabTokenOwnership(
        settings.token_path
    ) as competing:
        assert competing.acquired
