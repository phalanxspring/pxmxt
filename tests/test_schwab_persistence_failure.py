
"""Regression tests for Schwab token persistence failure protection."""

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
)


@pytest.fixture
def authenticated_client(monkeypatch, tmp_path):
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
            access_token="synthetic-original-token"
        ),
    )

    client = Mock()
    callbacks = {}

    def fake_factory(
        api_key,
        app_secret,
        token_read_func,
        token_write_func,
        **kwargs,
    ):
        callbacks["write"] = token_write_func
        return client

    factory = Mock(side_effect=fake_factory)

    monkeypatch.setattr(
        "schwab.auth.client_from_access_functions",
        factory,
    )

    try:
        assert get_schwab_client() is client

        yield client, callbacks, factory

    finally:
        clear_schwab_client_cache()


def simulate_persistence_failure(
    monkeypatch,
    callbacks,
):
    writer = Mock(
        side_effect=SchwabAuthError(
            "Synthetic token persistence failure."
        )
    )

    monkeypatch.setattr(
        schwab_auth,
        "_write_token",
        writer,
    )

    with pytest.raises(SchwabAuthError):
        callbacks["write"](
            make_schwab_credentials(
                access_token="synthetic-refreshed-token"
            )
        )

    writer.assert_called_once()


def test_persistence_failure_blocks_cached_client(
    authenticated_client,
    monkeypatch,
):
    client, callbacks, factory = authenticated_client

    simulate_persistence_failure(
        monkeypatch,
        callbacks,
    )

    with pytest.raises(SchwabAuthError):
        get_schwab_client()

    assert factory.call_count == 1


def test_persistence_failure_blocks_existing_provider(
    authenticated_client,
    monkeypatch,
):
    client, callbacks, factory = authenticated_client

    provider = SchwabMarketDataProvider(client)

    simulate_persistence_failure(
        monkeypatch,
        callbacks,
    )

    client.get_quote.reset_mock()

    with pytest.raises(SchwabAuthError):
        provider.get_underlying_quote("SPY")

    client.get_quote.assert_not_called()


def test_successful_persistence_preserves_cached_client(
    authenticated_client,
):
    client, callbacks, factory = authenticated_client

    refreshed_token = make_schwab_credentials(
        access_token="synthetic-refreshed-token"
    )

    callbacks["write"](refreshed_token)

    settings = SchwabOAuthSettings.from_environment()

    assert schwab_auth._read_token(
        settings
    ) == refreshed_token

    assert get_schwab_client() is client
    assert factory.call_count == 1
