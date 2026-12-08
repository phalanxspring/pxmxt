"""Verify synchronization across Schwab provider instances."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from itertools import product
from threading import Barrier, Event, Lock
from unittest.mock import Mock

import pytest

from app.data.providers.schwab import (
    SchwabDataError,
    SchwabMarketDataProvider,
)


OPERATIONS = (
    "quote",
    "chain",
    "history",
)


class SimulatedBrokerageError(RuntimeError):
    """Synthetic brokerage failure used to terminate SDK calls."""


class ConcurrentBrokerageClient:
    """Record overlapping SDK operations without network access."""

    def __init__(self):
        self._state_lock = Lock()
        self.first_entered = Event()
        self.second_entered = Event()
        self.release = Event()

        self.active = 0
        self.maximum_active = 0
        self.calls = []

    def _request(self, operation):
        with self._state_lock:
            self.active += 1
            self.maximum_active = max(
                self.maximum_active,
                self.active,
            )
            self.calls.append(operation)

            if len(self.calls) == 1:
                self.first_entered.set()
            else:
                self.second_entered.set()

        try:
            if not self.release.wait(timeout=5):
                raise AssertionError(
                    "Timed out waiting for test release."
                )

            raise SimulatedBrokerageError(
                "Synthetic brokerage response."
            )

        finally:
            with self._state_lock:
                self.active -= 1

    def get_quote(self, *args, **kwargs):
        return self._request("quote")

    def get_option_chain(self, *args, **kwargs):
        return self._request("chain")

    def get_price_history_every_day(
        self, *args, **kwargs
    ):
        return self._request("history")


def invoke(provider, operation):
    if operation == "quote":
        return provider.get_underlying_quote("SPY")

    if operation == "chain":
        return provider.get_option_chain(
            "SPY",
            strike_count=5,
        )

    if operation == "history":
        return provider.get_historical_prices(
            "SPY",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 4),
        )

    raise AssertionError(
        f"Unknown operation: {operation}"
    )


@pytest.mark.parametrize(
    ("first_operation", "second_operation"),
    list(product(OPERATIONS, repeat=2)),
)
def test_sdk_requests_are_serialized(
    first_operation,
    second_operation,
):
    client = ConcurrentBrokerageClient()

    first_provider = SchwabMarketDataProvider(client)
    second_provider = SchwabMarketDataProvider(client)

    second_ready = Barrier(2)

    def invoke_second():
        second_ready.wait(timeout=3)

        return invoke(
            second_provider,
            second_operation,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(
            invoke,
            first_provider,
            first_operation,
        )

        try:
            assert client.first_entered.wait(timeout=3)

            second = executor.submit(invoke_second)

            second_ready.wait(timeout=3)

            overlapped = client.second_entered.wait(
                timeout=0.25
            )

        finally:
            client.release.set()

        with pytest.raises(SimulatedBrokerageError):
            first.result(timeout=3)

        with pytest.raises(SimulatedBrokerageError):
            second.result(timeout=3)

    assert client.calls == [
        first_operation,
        second_operation,
    ]

    assert client.active == 0
    assert not overlapped, (
        "Concurrent Schwab SDK operations detected."
    )
    assert client.maximum_active == 1


@pytest.mark.parametrize("operation", OPERATIONS)
def test_sdk_failure_does_not_block_next_request(
    operation,
):
    client = Mock()

    client.get_quote.side_effect = (
        SimulatedBrokerageError("Synthetic failure.")
    )

    client.get_option_chain.side_effect = (
        SimulatedBrokerageError("Synthetic failure.")
    )

    client.get_price_history_every_day.side_effect = (
        SimulatedBrokerageError("Synthetic failure.")
    )

    provider = SchwabMarketDataProvider(client)

    with pytest.raises(SimulatedBrokerageError):
        invoke(provider, operation)

    with pytest.raises(SimulatedBrokerageError):
        invoke(provider, "quote")


def test_response_processing_does_not_hold_request_lock():
    processing_started = Event()
    processing_release = Event()
    second_request_entered = Event()

    first_response = Mock()

    def blocking_json():
        processing_started.set()

        if not processing_release.wait(timeout=5):
            raise AssertionError(
                "Response processing was not released."
            )

        return {}

    first_response.json.side_effect = blocking_json

    client = Mock()

    def second_request(*args, **kwargs):
        second_request_entered.set()

        raise SimulatedBrokerageError(
            "Synthetic second request."
        )

    client.get_quote.return_value = first_response
    client.get_option_chain.side_effect = second_request

    first_provider = SchwabMarketDataProvider(client)
    second_provider = SchwabMarketDataProvider(client)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(
            invoke,
            first_provider,
            "quote",
        )

        try:
            assert processing_started.wait(timeout=3)

            second = executor.submit(
                invoke,
                second_provider,
                "chain",
            )

            entered = second_request_entered.wait(
                timeout=1
            )

        finally:
            processing_release.set()

        with pytest.raises(SchwabDataError):
            first.result(timeout=3)

        with pytest.raises(SimulatedBrokerageError):
            second.result(timeout=3)

    assert entered, (
        "Brokerage request lock was held during "
        "response processing."
    )
