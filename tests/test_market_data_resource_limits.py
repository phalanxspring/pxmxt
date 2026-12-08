"""Tests for provider-independent market-data resource limits."""

import pytest

from app.data.resource_limits import (
    DEFAULT_MAX_OPTION_CONTRACTS,
    DEFAULT_MAX_OPTION_STRIKES,
    MarketDataResourceLimitError,
)


def test_default_contract_limit():
    assert DEFAULT_MAX_OPTION_CONTRACTS == 1000


def test_default_strike_limit():
    assert DEFAULT_MAX_OPTION_STRIKES == 50


def test_resource_limit_error_is_runtime_error():
    assert issubclass(
        MarketDataResourceLimitError,
        RuntimeError,
    )


def test_resource_limit_error_preserves_message():
    with pytest.raises(
        MarketDataResourceLimitError,
        match="Contract budget exceeded",
    ):
        raise MarketDataResourceLimitError(
            "Contract budget exceeded."
        )
