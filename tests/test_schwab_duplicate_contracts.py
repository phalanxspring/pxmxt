"""Raw option-chain duplicate identity regression tests."""

from copy import deepcopy
from datetime import timedelta
from unittest.mock import Mock

import pytest

from app.data.providers import schwab
from app.data.providers.schwab import SchwabDataError

from test_schwab_provider_limits import (
    EXPIRATION,
    make_payload,
    make_provider,
)


KEY = f"{EXPIRATION.isoformat()}:30"


@pytest.mark.parametrize(
    "first_prices, second_prices",
    [
        ((1.0, 1.1), (1.0, 1.1)),
        ((1.0, 1.1), (1.2, 1.1)),
        ((1.2, 1.1), (1.0, 1.1)),
        ((1.2, 1.1), (1.2, 1.1)),
        ((None, 1.1), (1.0, 1.1)),
        ((1.0, None), (1.0, 1.1)),
        ((None, None), (None, None)),
    ],
)
def test_duplicate_identity_rejected_before_prices(
    first_prices,
    second_prices,
):
    payload = make_payload(put_count=2)

    entries = payload["putExpDateMap"][KEY]["90.0"]

    entries[1]["symbol"] = entries[0]["symbol"]

    entries[0]["bid"], entries[0]["ask"] = first_prices
    entries[1]["bid"], entries[1]["ask"] = second_prices

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="(?i)duplicate",
    ):
        provider.get_option_chain("TEST")


def test_duplicate_across_option_maps():
    payload = make_payload(
        put_count=1,
        call_count=1,
    )

    put = payload["putExpDateMap"][KEY]["90.0"][0]
    call = payload["callExpDateMap"][KEY]["90.0"][0]

    put["symbol"] = call["symbol"]

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="(?i)duplicate",
    ):
        provider.get_option_chain("TEST")


def test_duplicate_across_strike_batches():
    payload = make_payload(put_count=1)

    strikes = payload["putExpDateMap"][KEY]

    duplicate = deepcopy(strikes["90.0"][0])
    duplicate["strikePrice"] = 95.0

    strikes["95.0"] = [duplicate]

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="(?i)duplicate",
    ):
        provider.get_option_chain("TEST")


def test_duplicate_across_expiration_batches():
    payload = make_payload(put_count=1)

    duplicate = deepcopy(
        payload["putExpDateMap"][KEY]["90.0"][0]
    )

    later = EXPIRATION + timedelta(days=30)

    duplicate["expirationDate"] = later.isoformat()

    payload["putExpDateMap"][
        f"{later.isoformat()}:60"
    ] = {"90.0": [duplicate]}

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="(?i)duplicate",
    ):
        provider.get_option_chain("TEST")


def test_duplicate_in_excluded_option_type():
    payload = make_payload(
        put_count=1,
        call_count=2,
    )

    calls = payload["callExpDateMap"][KEY]["90.0"]

    calls[1]["symbol"] = calls[0]["symbol"]

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="(?i)duplicate",
    ):
        provider.get_option_chain(
            "TEST",
            option_type="put",
        )


def test_duplicate_in_excluded_expiration():
    payload = make_payload(put_count=1)

    duplicate = deepcopy(
        payload["putExpDateMap"][KEY]["90.0"][0]
    )

    later = EXPIRATION + timedelta(days=60)

    payload["putExpDateMap"][
        f"{later.isoformat()}:90"
    ] = {"90.0": [duplicate]}

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="(?i)duplicate",
    ):
        provider.get_option_chain(
            "TEST",
            to_date=EXPIRATION,
        )


def test_duplicate_constructs_no_option_quotes(
    monkeypatch,
):
    constructor = Mock(wraps=schwab.OptionQuote)

    monkeypatch.setattr(
        schwab,
        "OptionQuote",
        constructor,
    )

    payload = make_payload(put_count=2)

    entries = payload["putExpDateMap"][KEY]["90.0"]

    entries[1]["symbol"] = entries[0]["symbol"]

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="(?i)duplicate",
    ):
        provider.get_option_chain("TEST")

    constructor.assert_not_called()


def test_distinct_roots_at_same_strike_are_not_duplicates():
    payload = make_payload(put_count=5)

    provider, _ = make_provider(payload)

    chain = provider.get_option_chain("TEST")

    assert len(chain.contracts) == 5

    assert len({
        quote.contract.contract_symbol
        for quote in chain.contracts
    }) == 5


def test_distinct_calls_and_puts_are_not_duplicates():
    payload = make_payload(
        put_count=3,
        call_count=3,
    )

    provider, _ = make_provider(payload)

    chain = provider.get_option_chain("TEST")

    assert len(chain.contracts) == 6


def test_duplicate_detection_does_not_mutate_payload():
    payload = make_payload(put_count=2)

    entries = payload["putExpDateMap"][KEY]["90.0"]

    entries[1]["symbol"] = entries[0]["symbol"]

    original = deepcopy(payload)

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="(?i)duplicate",
    ):
        provider.get_option_chain("TEST")

    assert payload == original


def test_duplicate_tracking_is_local_to_each_response():
    payload = make_payload(put_count=2)

    provider, _ = make_provider(payload)

    first = provider.get_option_chain("TEST")
    second = provider.get_option_chain("TEST")

    assert len(first.contracts) == 2
    assert len(second.contracts) == 2
