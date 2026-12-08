
"""Tests for Schwab option-chain normalization limits."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock

import pytest

from app.data.providers import schwab
from app.data.resource_limits import (
    MarketDataResourceLimitError,
)
from app.data.providers.schwab import (
    SchwabMarketDataProvider,
)
from app.data.services.market_data import MarketDataService


NOW = datetime(
    2026, 12, 6, 20, 0,
    tzinfo=timezone.utc,
)

EXPIRATION = NOW.date() + timedelta(days=30)

TIMESTAMP = int(NOW.timestamp() * 1000)


def make_entry(
    symbol,
    strike=90.0,
    *,
    expiration=EXPIRATION,
):
    right = "C" if symbol.startswith("C") else "P"

    # Distinct synthetic roots allow multiple contracts
    # at the same strike and expiration.
    root = f"T{symbol}"

    if len(root) > 6:
        raise ValueError("Synthetic option root is too long.")

    strike_millis = Decimal(str(strike)) * 1000

    if strike_millis != strike_millis.to_integral_value():
        raise ValueError("Invalid synthetic strike precision.")

    contract_symbol = (
        f"{root:<6}"
        f"{expiration:%y%m%d}"
        f"{right}"
        f"{int(strike_millis):08d}"
    )

    return {
        "symbol": contract_symbol,
        "strikePrice": strike,
        "expirationDate": expiration.isoformat(),
        "multiplier": 100,
        "bid": 1.0,
        "ask": 1.1,
        "last": 1.05,
        "bidSize": 20,
        "askSize": 20,
        "totalVolume": 500,
        "openInterest": 2000,
        "volatility": 25.0,
        "quoteTimeInLong": TIMESTAMP,
    }


def make_payload(
    *,
    put_count=0,
    call_count=0,
):
    expiration_key = (
        f"{EXPIRATION.isoformat()}:30"
    )

    puts = [
        make_entry(f"P{index}")
        for index in range(put_count)
    ]

    calls = [
        make_entry(f"C{index}")
        for index in range(call_count)
    ]

    return {
        "symbol": "TEST",
        "status": "SUCCESS",
        "underlyingPrice": 100.0,
        "putExpDateMap": {
            expiration_key: {
                "90.0": puts,
            },
        },
        "callExpDateMap": {
            expiration_key: {
                "90.0": calls,
            },
        },
    }


def make_provider(payload, **kwargs):
    response = Mock()

    response.json.return_value = payload

    client = Mock()

    client.get_option_chain.return_value = (
        response
    )

    provider = SchwabMarketDataProvider(
        client,
        **kwargs,
    )

    return provider, client


def test_provider_limit_is_optional():
    provider, _ = make_provider(
        make_payload(put_count=5)
    )

    chain = provider.get_option_chain("TEST")

    assert len(chain.contracts) == 5


def test_provider_accepts_explicit_none_limit():
    provider, _ = make_provider(
        make_payload(put_count=5),
        max_contracts=None,
    )

    chain = provider.get_option_chain("TEST")

    assert len(chain.contracts) == 5


def test_provider_accepts_chain_below_limit():
    provider, _ = make_provider(
        make_payload(put_count=2),
        max_contracts=3,
    )

    chain = provider.get_option_chain("TEST")

    assert len(chain.contracts) == 2


def test_provider_accepts_chain_at_limit():
    provider, _ = make_provider(
        make_payload(put_count=3),
        max_contracts=3,
    )

    chain = provider.get_option_chain("TEST")

    assert len(chain.contracts) == 3


def test_provider_rejects_chain_above_limit():
    provider, client = make_provider(
        make_payload(put_count=4),
        max_contracts=3,
    )

    with pytest.raises(
        MarketDataResourceLimitError,
        match="normalization limit of 3 contracts",
    ):
        provider.get_option_chain("TEST")

    client.get_option_chain.assert_called_once()


@pytest.mark.parametrize(
    "limit",
    [
        0,
        -1,
        True,
        False,
        1.5,
        "100",
        float("inf"),
        float("nan"),
    ],
)
def test_provider_rejects_invalid_limits(limit):
    client = Mock()

    with pytest.raises(
        ValueError,
        match="max_contracts",
    ):
        SchwabMarketDataProvider(
            client,
            max_contracts=limit,
        )

    client.get_option_chain.assert_not_called()


def test_provider_counts_calls_and_puts_together():
    provider, _ = make_provider(
        make_payload(
            put_count=2,
            call_count=2,
        ),
        max_contracts=3,
    )

    with pytest.raises(
        MarketDataResourceLimitError,
        match="normalization limit of 3 contracts",
    ):
        provider.get_option_chain("TEST")


def test_provider_accepts_combined_chain_at_limit():
    provider, _ = make_provider(
        make_payload(
            put_count=2,
            call_count=2,
        ),
        max_contracts=4,
    )

    chain = provider.get_option_chain("TEST")

    assert len(chain.contracts) == 4

    assert {
        quote.contract.option_type
        for quote in chain.contracts
    } == {"call", "put"}


def test_provider_excludes_unrequested_option_types():
    provider, _ = make_provider(
        make_payload(
            put_count=2,
            call_count=10,
        ),
        max_contracts=12,
    )

    chain = provider.get_option_chain(
        "TEST",
        option_type="put",
    )

    assert len(chain.contracts) == 2

    assert all(
        quote.contract.option_type == "put"
        for quote in chain.contracts
    )


def test_provider_excludes_unrequested_expirations():
    payload = make_payload(
        put_count=2
    )

    later_expiration = (
        EXPIRATION + timedelta(days=60)
    )

    later_key = (
        f"{later_expiration.isoformat()}:90"
    )

    payload["putExpDateMap"][later_key] = {
        "95.0": [
            make_entry(
                f"L{index}",
                strike=95.0,
                expiration=later_expiration,
            )
            for index in range(10)
        ],
    }

    provider, _ = make_provider(
        payload,
        max_contracts=12,
    )

    chain = provider.get_option_chain(
        "TEST",
        from_date=NOW.date(),
        to_date=EXPIRATION,
    )

    assert len(chain.contracts) == 2


def test_provider_counts_across_expirations():
    payload = make_payload(
        put_count=2
    )

    later_expiration = (
        EXPIRATION + timedelta(days=15)
    )

    later_key = (
        f"{later_expiration.isoformat()}:45"
    )

    payload["putExpDateMap"][later_key] = {
        "95.0": [
            make_entry(
                "L1",
                strike=95.0,
                expiration=later_expiration,
            ),
            make_entry(
                "L2",
                strike=95.0,
                expiration=later_expiration,
            ),
        ],
    }

    provider, _ = make_provider(
        payload,
        max_contracts=3,
    )

    with pytest.raises(
        MarketDataResourceLimitError,
        match="normalization limit of 3 contracts",
    ):
        provider.get_option_chain("TEST")


def test_provider_counts_across_strike_batches():
    payload = make_payload(
        put_count=2
    )

    expiration_key = (
        f"{EXPIRATION.isoformat()}:30"
    )

    payload["putExpDateMap"][
        expiration_key
    ]["95.0"] = [
        make_entry("P95A", strike=95.0),
        make_entry("P95B", strike=95.0),
    ]

    provider, _ = make_provider(
        payload,
        max_contracts=3,
    )

    with pytest.raises(
        MarketDataResourceLimitError,
        match="normalization limit of 3 contracts",
    ):
        provider.get_option_chain("TEST")


def test_oversized_batch_is_not_normalized(
    monkeypatch,
):
    constructor = Mock(
        side_effect=AssertionError(
            "Oversized batch must not be normalized."
        )
    )

    monkeypatch.setattr(
        schwab,
        "OptionQuote",
        constructor,
    )

    provider, _ = make_provider(
        make_payload(put_count=4),
        max_contracts=3,
    )

    with pytest.raises(
        MarketDataResourceLimitError,
        match="normalization limit of 3 contracts",
    ):
        provider.get_option_chain("TEST")

    constructor.assert_not_called()


def test_provider_stops_before_normalizing_excess_batch(
    monkeypatch,
):
    original_constructor = schwab.OptionQuote

    constructor = Mock(
        wraps=original_constructor
    )

    monkeypatch.setattr(
        schwab,
        "OptionQuote",
        constructor,
    )

    provider, _ = make_provider(
        make_payload(
            put_count=2,
            call_count=2,
        ),
        max_contracts=3,
    )

    with pytest.raises(
        MarketDataResourceLimitError,
        match="normalization limit of 3 contracts",
    ):
        provider.get_option_chain("TEST")

    constructor.assert_not_called()


def test_provider_accepts_empty_chain():
    provider, _ = make_provider(
        make_payload(),
        max_contracts=1,
    )

    chain = provider.get_option_chain("TEST")

    assert chain.contracts == []


def test_market_data_service_propagates_provider_limit_error():
    provider, _ = make_provider(
        make_payload(put_count=4),
        max_contracts=3,
    )

    service = MarketDataService(provider)

    with pytest.raises(
        MarketDataResourceLimitError,
        match="normalization limit of 3 contracts",
    ):
        service.get_option_chain("TEST")
