
"""Exercise actual OAuth token persistence failure behavior offline."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event
from time import time
from unittest.mock import Mock

import httpx2
import pytest

from schwab import auth

from app.data.providers import schwab_auth
from app.data.providers import schwab as schwab_provider
from app.data.providers.schwab import SchwabMarketDataProvider
from app.data.providers.schwab_auth import (
    SchwabAuthError,
    SchwabOAuthSettings,
    clear_schwab_client_cache,
    get_schwab_client,
)

from tests.test_schwab_oauth_concurrency import (
    SimulatedOAuthServer,
    OLD_ACCESS_TOKEN,
    NEW_ACCESS_TOKEN,
    REFRESH_TOKEN,
    assert_valid_quote,
)


@pytest.fixture
def oauth_integration(monkeypatch, tmp_path):
    """Construct the real SDK client using an offline transport."""

    token_path = (
        tmp_path / "private" / "schwab-token.json"
    )

    monkeypatch.setenv(
        "SCHWAB_API_KEY", "synthetic-client-id"
    )
    monkeypatch.setenv(
        "SCHWAB_APP_SECRET", "synthetic-client-secret"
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

    original_token = {
        "creation_timestamp": int(time()) - 7200,
        "token": {
            "access_token": OLD_ACCESS_TOKEN,
            "refresh_token": REFRESH_TOKEN,
            "token_type": "Bearer",
            "expires_at": int(time()) - 3600,
        },
    }

    schwab_auth._write_token(
        settings,
        original_token,
    )

    server = SimulatedOAuthServer()

    original_session_factory = auth.OAuth2Client
    sessions = []

    def offline_session_factory(*args, **kwargs):
        kwargs["transport"] = httpx2.MockTransport(
            server.handle_request
        )
        kwargs["trust_env"] = False

        session = original_session_factory(
            *args,
            **kwargs,
        )

        sessions.append(session)

        return session

    monkeypatch.setattr(
        auth,
        "OAuth2Client",
        offline_session_factory,
    )

    try:
        client = get_schwab_client()

        assert len(sessions) == 1

        yield (
            client,
            sessions[0],
            server,
            settings,
            original_token,
        )

    finally:
        clear_schwab_client_cache()

        for session in sessions:
            session.close()


def install_failing_writer(monkeypatch):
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

    return writer


def test_actual_refresh_persistence_failure(
    oauth_integration,
    monkeypatch,
):
    (
        client,
        session,
        server,
        settings,
        original_token,
    ) = oauth_integration

    writer = install_failing_writer(monkeypatch)

    provider = SchwabMarketDataProvider(client)

    with pytest.raises(
        SchwabAuthError,
        match="Synthetic token persistence failure",
    ):
        provider.get_underlying_quote("SPY")

    # Authlib has already replaced its in-memory token.
    assert (
        session.token["access_token"]
        == NEW_ACCESS_TOKEN
    )

    # Persistent storage has not been updated.
    assert (
        schwab_auth._read_token(settings)
        == original_token
    )

    assert server.refresh_count == 1
    assert server.quote_count == 0

    writer.assert_called_once()


def test_failed_refresh_blocks_existing_provider(
    oauth_integration,
    monkeypatch,
):
    client, session, server, _, _ = oauth_integration

    writer = install_failing_writer(monkeypatch)

    provider = SchwabMarketDataProvider(client)

    with pytest.raises(SchwabAuthError):
        provider.get_underlying_quote("SPY")

    for _ in range(3):
        with pytest.raises(
            SchwabAuthError,
            match="authentication state is unsafe",
        ):
            provider.get_underlying_quote("SPY")

    assert server.refresh_count == 1
    assert server.quote_count == 0

    writer.assert_called_once()


def test_failed_refresh_blocks_cached_client(
    oauth_integration,
    monkeypatch,
):
    client, _, server, _, _ = oauth_integration

    writer = install_failing_writer(monkeypatch)

    provider = SchwabMarketDataProvider(client)

    with pytest.raises(SchwabAuthError):
        provider.get_underlying_quote("SPY")

    for _ in range(3):
        with pytest.raises(
            SchwabAuthError,
            match="authentication state is unsafe",
        ):
            get_schwab_client()

    assert server.refresh_count == 1
    assert server.quote_count == 0

    writer.assert_called_once()


@pytest.mark.parametrize(
    "request_count",
    [2, 4, 8],
)
def test_failed_refresh_blocks_waiting_requests(
    oauth_integration,
    monkeypatch,
    request_count,
):
    client, _, server, _, _ = oauth_integration

    server.block_refresh = True

    writer = install_failing_writer(monkeypatch)

    providers = [
        SchwabMarketDataProvider(client)
        for _ in range(request_count)
    ]

    waiting = [
        Event()
        for _ in range(request_count)
    ]

    # Observe entry into the actual request-lock boundary.
    original_lock = schwab_provider.schwab_request_lock

    from threading import local

    thread_state = local()

    @contextmanager
    def observed_request_lock():
        waiting[thread_state.index].set()

        with original_lock():
            yield

    monkeypatch.setattr(
        schwab_provider,
        "schwab_request_lock",
        observed_request_lock,
    )

    def invoke(index):
        thread_state.index = index

        return providers[index].get_underlying_quote(
            "SPY"
        )

    with ThreadPoolExecutor(
        max_workers=request_count
    ) as executor:

        first = executor.submit(invoke, 0)

        try:
            assert server.refresh_started.wait(
                timeout=3
            )

            remaining = [
                executor.submit(invoke, index)
                for index in range(
                    1,
                    request_count,
                )
            ]

            for event in waiting:
                assert event.wait(timeout=3)

        finally:
            server.refresh_release.set()

        with pytest.raises(
            SchwabAuthError,
            match="Synthetic token persistence failure",
        ):
            first.result(timeout=5)

        for future in remaining:
            with pytest.raises(
                SchwabAuthError,
                match="authentication state is unsafe",
            ):
                future.result(timeout=5)

    assert server.refresh_count == 1
    assert server.quote_count == 0

    writer.assert_called_once()

    with pytest.raises(SchwabAuthError):
        get_schwab_client()


def test_successful_actual_refresh_remains_usable(
    oauth_integration,
):
    (
        client,
        session,
        server,
        settings,
        original_token,
    ) = oauth_integration

    first_provider = SchwabMarketDataProvider(client)
    second_provider = SchwabMarketDataProvider(client)

    first_quote = first_provider.get_underlying_quote(
        "SPY"
    )

    second_quote = second_provider.get_underlying_quote(
        "SPY"
    )

    assert_valid_quote(first_quote)
    assert_valid_quote(second_quote)

    assert get_schwab_client() is client

    assert (
        session.token["access_token"]
        == NEW_ACCESS_TOKEN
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
        == REFRESH_TOKEN
    )

    assert server.refresh_count == 1
    assert server.quote_count == 2

    assert server.authorization_headers == [
        f"Bearer {NEW_ACCESS_TOKEN}",
        f"Bearer {NEW_ACCESS_TOKEN}",
    ]
