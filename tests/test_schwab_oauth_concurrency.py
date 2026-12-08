"""Exercise actual Schwab OAuth refresh behavior offline."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from time import time
from urllib.parse import parse_qs

import httpx2
import pytest

from authlib.integrations.httpx_client import OAuth2Client
from schwab.client import Client

from app.data.providers.schwab import (
    SchwabMarketDataProvider,
)


TOKEN_ENDPOINT = (
    "https://api.schwabapi.com/v1/oauth/token"
)

OLD_ACCESS_TOKEN = "synthetic-expired-access-token"
NEW_ACCESS_TOKEN = "synthetic-refreshed-access-token"
REFRESH_TOKEN = "synthetic-refresh-token"


class SimulatedOAuthServer:
    """Offline OAuth and market-data transport."""

    def __init__(self, *, block_refresh=False):
        self.state_lock = Lock()

        self.refresh_started = Event()
        self.refresh_release = Event()
        self.duplicate_refresh = Event()

        self.block_refresh = block_refresh

        self.refresh_count = 0
        self.quote_count = 0

        self.authorization_headers = []
        self.refresh_requests = []
        self.persisted_tokens = []
        self.events = []

    def persist_token(self, token, **kwargs):
        with self.state_lock:
            self.persisted_tokens.append(dict(token))
            self.events.append("persist")

    def handle_request(self, request):
        if (
            request.method == "POST"
            and str(request.url) == TOKEN_ENDPOINT
        ):
            return self.refresh(request)

        if (
            request.method == "GET"
            and request.url.path
            == "/marketdata/v1/SPY/quotes"
        ):
            return self.quote(request)

        raise AssertionError(
            "Unexpected simulated HTTP request."
        )

    def refresh(self, request):
        body = parse_qs(
            request.content.decode("utf-8")
        )

        with self.state_lock:
            self.refresh_count += 1
            self.refresh_requests.append(body)
            self.events.append("refresh")

            if self.refresh_count > 1:
                self.duplicate_refresh.set()

        self.refresh_started.set()

        if self.block_refresh:
            if not self.refresh_release.wait(timeout=5):
                raise AssertionError(
                    "Simulated refresh was not released."
                )

        return httpx2.Response(
            200,
            json={
                "access_token": NEW_ACCESS_TOKEN,
                "refresh_token": REFRESH_TOKEN,
                "token_type": "Bearer",
                "expires_in": 1800,
                "expires_at": int(time()) + 1800,
            },
        )

    def quote(self, request):
        authorization = request.headers.get(
            "Authorization"
        )

        with self.state_lock:
            self.quote_count += 1
            self.authorization_headers.append(
                authorization
            )
            self.events.append("quote")

        return httpx2.Response(
            200,
            json={
                "SPY": {
                    "symbol": "SPY",
                    "assetMainType": "EQUITY",
                    "realtime": True,
                    "quote": {
                        "bidPrice": 100.00,
                        "askPrice": 100.10,
                        "lastPrice": 100.05,
                        "quoteTime": int(time() * 1000),
                    },
                }
            },
        )


def make_oauth_session(server, *, expired):
    expires_at = (
        int(time()) - 3600
        if expired
        else int(time()) + 1800
    )

    return OAuth2Client(
        client_id="synthetic-client-id",
        client_secret="synthetic-client-secret",
        token_endpoint=TOKEN_ENDPOINT,
        token_endpoint_auth_method="client_secret_basic",
        token={
            "access_token": OLD_ACCESS_TOKEN,
            "refresh_token": REFRESH_TOKEN,
            "token_type": "Bearer",
            "expires_at": expires_at,
        },
        update_token=server.persist_token,
        transport=httpx2.MockTransport(
            server.handle_request
        ),
        trust_env=False,
    )


def make_provider(session):
    client = Client(
        "synthetic-client-id",
        session,
        enforce_enums=False,
    )

    return SchwabMarketDataProvider(client)


def assert_valid_quote(quote):
    assert quote.symbol == "SPY"
    assert quote.bid == 100.00
    assert quote.ask == 100.10
    assert quote.last == 100.05


def test_valid_token_does_not_refresh():
    server = SimulatedOAuthServer()

    with make_oauth_session(
        server,
        expired=False,
    ) as session:
        provider = make_provider(session)

        quote = provider.get_underlying_quote("SPY")

        assert_valid_quote(quote)

    assert server.refresh_count == 0
    assert server.quote_count == 1
    assert server.persisted_tokens == []

    assert server.authorization_headers == [
        f"Bearer {OLD_ACCESS_TOKEN}"
    ]


def test_expired_token_refreshes_and_persists():
    server = SimulatedOAuthServer()

    with make_oauth_session(
        server,
        expired=True,
    ) as session:
        provider = make_provider(session)

        quote = provider.get_underlying_quote("SPY")

        assert_valid_quote(quote)

        assert (
            session.token["access_token"]
            == NEW_ACCESS_TOKEN
        )

    assert server.refresh_count == 1
    assert server.quote_count == 1
    assert len(server.persisted_tokens) == 1

    assert server.refresh_requests[0][
        "grant_type"
    ] == ["refresh_token"]

    assert server.refresh_requests[0][
        "refresh_token"
    ] == [REFRESH_TOKEN]

    assert server.persisted_tokens[0][
        "access_token"
    ] == NEW_ACCESS_TOKEN

    assert server.authorization_headers == [
        f"Bearer {NEW_ACCESS_TOKEN}"
    ]

    assert server.events == [
        "refresh",
        "persist",
        "quote",
    ]


def test_refreshed_token_is_reused():
    server = SimulatedOAuthServer()

    with make_oauth_session(
        server,
        expired=True,
    ) as session:
        provider = make_provider(session)

        for _ in range(3):
            quote = provider.get_underlying_quote("SPY")
            assert_valid_quote(quote)

    assert server.refresh_count == 1
    assert server.quote_count == 3
    assert len(server.persisted_tokens) == 1

    assert server.authorization_headers == [
        f"Bearer {NEW_ACCESS_TOKEN}"
    ] * 3


@pytest.mark.parametrize(
    "request_count",
    [2, 4, 8],
)
def test_concurrent_requests_refresh_only_once(
    request_count,
):
    server = SimulatedOAuthServer(
        block_refresh=True
    )

    with make_oauth_session(
        server,
        expired=True,
    ) as session:
        client = Client(
            "synthetic-client-id",
            session,
            enforce_enums=False,
        )

        providers = [
            SchwabMarketDataProvider(client)
            for _ in range(request_count)
        ]

        ready = [
            Event()
            for _ in range(request_count)
        ]

        def invoke(index):
            ready[index].set()

            return providers[
                index
            ].get_underlying_quote("SPY")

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

                for event in ready:
                    assert event.wait(timeout=3)

                duplicate = (
                    server.duplicate_refresh.wait(
                        timeout=0.25
                    )
                )

            finally:
                server.refresh_release.set()

            quotes = [
                first.result(timeout=5)
            ]

            quotes.extend(
                future.result(timeout=5)
                for future in remaining
            )

        for quote in quotes:
            assert_valid_quote(quote)

        assert (
            session.token["access_token"]
            == NEW_ACCESS_TOKEN
        )

    assert not duplicate
    assert server.refresh_count == 1
    assert server.quote_count == request_count
    assert len(server.persisted_tokens) == 1

    assert server.authorization_headers == [
        f"Bearer {NEW_ACCESS_TOKEN}"
    ] * request_count

    assert server.events == [
        "refresh",
        "persist",
    ] + ["quote"] * request_count
