"""Validate concurrent Schwab authentication lifecycle operations."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock

import pytest

from app.data.providers import schwab_auth
from app.data.providers.schwab import (
    SchwabMarketDataProvider,
)
from app.data.providers.schwab_auth import (
    SchwabAuthError,
    clear_schwab_client_cache,
    get_schwab_client,
)
from app.data.providers.schwab_token_ownership import (
    SchwabTokenOwnership,
    SchwabTokenOwnershipError,
)

from tests.test_schwab_oauth_persistence_integration import (
    oauth_integration,
)
from tests.test_schwab_oauth_concurrency import (
    NEW_ACCESS_TOKEN,
    assert_valid_quote,
)
from tests.test_schwab_request_concurrency import (
    OPERATIONS,
    SimulatedBrokerageError,
    invoke,
)


def assert_token_owned(settings):
    """Verify another owner cannot acquire the token."""

    competing = SchwabTokenOwnership(
        settings.token_path
    )

    try:
        with pytest.raises(
            SchwabTokenOwnershipError
        ):
            competing.acquire()

    finally:
        competing.release()


def assert_token_released(settings):
    """Verify exclusive ownership has been released."""

    with SchwabTokenOwnership(
        settings.token_path
    ) as competing:
        assert competing.acquired


@pytest.mark.parametrize("operation", OPERATIONS)
def test_cache_clear_waits_for_active_sdk_request(
    oauth_integration,
    monkeypatch,
    operation,
):
    client, _, _, settings, _ = oauth_integration

    request_entered = Event()
    request_release = Event()
    retirement_started = Event()
    retirement_finished = Event()

    provider = SchwabMarketDataProvider(client)

    method_name = {
        "quote": "get_quote",
        "chain": "get_option_chain",
        "history": "get_price_history_every_day",
    }[operation]

    def blocking_request(*args, **kwargs):
        request_entered.set()

        if not request_release.wait(timeout=5):
            raise AssertionError(
                "Active SDK request was not released."
            )

        raise SimulatedBrokerageError(
            "Synthetic brokerage failure."
        )

    sdk_method = Mock(
        side_effect=blocking_request
    )

    monkeypatch.setattr(
        client,
        method_name,
        sdk_method,
    )

    def retire():
        retirement_started.set()

        clear_schwab_client_cache()

        retirement_finished.set()

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:

        request = executor.submit(
            invoke,
            provider,
            operation,
        )

        try:
            assert request_entered.wait(timeout=3)

            retirement = executor.submit(retire)

            assert retirement_started.wait(
                timeout=3
            )

            assert not retirement_finished.wait(
                timeout=0.25
            )

            assert_token_owned(settings)

        finally:
            request_release.set()

        with pytest.raises(
            SimulatedBrokerageError
        ):
            request.result(timeout=5)

        retirement.result(timeout=5)

    assert retirement_finished.is_set()

    assert_token_released(settings)

    with pytest.raises(
        SchwabAuthError,
        match="retired",
    ):
        invoke(provider, operation)

    sdk_method.assert_called_once()


def test_cache_clear_waits_for_actual_oauth_refresh(
    oauth_integration,
):
    (
        client,
        session,
        server,
        settings,
        original_token,
    ) = oauth_integration

    server.block_refresh = True

    provider = SchwabMarketDataProvider(client)

    retirement_started = Event()
    retirement_finished = Event()

    def retire():
        retirement_started.set()

        clear_schwab_client_cache()

        retirement_finished.set()

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:

        request = executor.submit(
            provider.get_underlying_quote,
            "SPY",
        )

        try:
            assert server.refresh_started.wait(
                timeout=3
            )

            retirement = executor.submit(retire)

            assert retirement_started.wait(
                timeout=3
            )

            assert not retirement_finished.wait(
                timeout=0.25
            )

            assert_token_owned(settings)

            assert (
                schwab_auth._read_token(settings)
                == original_token
            )

        finally:
            server.refresh_release.set()

        quote = request.result(timeout=5)

        retirement.result(timeout=5)

    assert_valid_quote(quote)

    assert retirement_finished.is_set()

    assert server.refresh_count == 1
    assert server.quote_count == 1

    persisted = schwab_auth._read_token(settings)

    assert (
        persisted["token"]["access_token"]
        == NEW_ACCESS_TOKEN
    )

    assert (
        persisted["creation_timestamp"]
        == original_token["creation_timestamp"]
    )

    assert_token_released(settings)

    with pytest.raises(
        SchwabAuthError,
        match="retired",
    ):
        provider.get_underlying_quote("SPY")

    assert server.quote_count == 1


def test_settings_change_waits_for_token_persistence(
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

    provider = SchwabMarketDataProvider(client)

    persistence_started = Event()
    persistence_release = Event()

    replacement_started = Event()
    replacement_finished = Event()

    original_writer = schwab_auth._write_token

    def blocking_writer(
        write_settings,
        token,
    ):
        persistence_started.set()

        if not persistence_release.wait(
            timeout=5
        ):
            raise AssertionError(
                "Token persistence was not released."
            )

        original_writer(
            write_settings,
            token,
        )

    monkeypatch.setattr(
        schwab_auth,
        "_write_token",
        blocking_writer,
    )

    def replace_client():
        replacement_started.set()

        replacement = get_schwab_client()

        replacement_finished.set()

        return replacement

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:

        request = executor.submit(
            provider.get_underlying_quote,
            "SPY",
        )

        try:
            assert persistence_started.wait(
                timeout=3
            )

            monkeypatch.setenv(
                "SCHWAB_APP_SECRET",
                "synthetic-replacement-secret",
            )

            replacement = executor.submit(
                replace_client
            )

            assert replacement_started.wait(
                timeout=3
            )

            assert not replacement_finished.wait(
                timeout=0.25
            )

            assert_token_owned(settings)

            assert (
                schwab_auth._read_token(settings)
                == original_token
            )

        finally:
            persistence_release.set()

        quote = request.result(timeout=5)

        new_client = replacement.result(
            timeout=5
        )

    assert_valid_quote(quote)

    assert replacement_finished.is_set()

    assert new_client is not client

    assert get_schwab_client() is new_client

    assert_token_owned(settings)

    with pytest.raises(
        SchwabAuthError,
        match="retired",
    ):
        provider.get_underlying_quote("SPY")

    replacement_provider = (
        SchwabMarketDataProvider(new_client)
    )

    replacement_quote = (
        replacement_provider.get_underlying_quote(
            "SPY"
        )
    )

    assert_valid_quote(replacement_quote)

    assert server.refresh_count == 1
    assert server.quote_count == 2

    persisted = schwab_auth._read_token(settings)

    assert (
        persisted["token"]["access_token"]
        == NEW_ACCESS_TOKEN
    )


def test_failed_persistence_allows_cache_retirement(
    oauth_integration,
    monkeypatch,
):
    client, _, server, settings, _ = (
        oauth_integration
    )

    provider = SchwabMarketDataProvider(client)

    persistence_started = Event()
    persistence_release = Event()

    retirement_started = Event()
    retirement_finished = Event()

    def failing_writer(*args, **kwargs):
        persistence_started.set()

        if not persistence_release.wait(
            timeout=5
        ):
            raise AssertionError(
                "Failing writer was not released."
            )

        raise SchwabAuthError(
            "Synthetic token persistence failure."
        )

    monkeypatch.setattr(
        schwab_auth,
        "_write_token",
        failing_writer,
    )

    def retire():
        retirement_started.set()

        clear_schwab_client_cache()

        retirement_finished.set()

    with ThreadPoolExecutor(
        max_workers=2
    ) as executor:

        request = executor.submit(
            provider.get_underlying_quote,
            "SPY",
        )

        try:
            assert persistence_started.wait(
                timeout=3
            )

            retirement = executor.submit(retire)

            assert retirement_started.wait(
                timeout=3
            )

            assert not retirement_finished.wait(
                timeout=0.25
            )

            assert_token_owned(settings)

        finally:
            persistence_release.set()

        with pytest.raises(
            SchwabAuthError,
            match="Synthetic token persistence failure",
        ):
            request.result(timeout=5)

        retirement.result(timeout=5)

    assert retirement_finished.is_set()

    assert server.refresh_count == 1
    assert server.quote_count == 0

    assert_token_released(settings)

    with pytest.raises(
        SchwabAuthError,
        match="retired",
    ):
        provider.get_underlying_quote("SPY")
