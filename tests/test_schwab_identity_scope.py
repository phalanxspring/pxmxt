"""Verify contract identity integrity across the complete raw chain."""

from copy import deepcopy
from datetime import timedelta
from unittest.mock import Mock

import pytest

from app.data.providers import schwab
from app.data.providers.schwab import SchwabDataError

from test_schwab_option_identity import (
    EXPIRATION,
    EXPIRATION_KEY,
    contract_entry,
    make_payload,
    make_provider,
)


def scope_parameters(scope):
    """Return parameters that exclude the fixture contract."""

    if scope == "option_type":
        return {"option_type": "put"}

    if scope == "expiration_before":
        return {
            "from_date": EXPIRATION + timedelta(days=1)
        }

    if scope == "expiration_after":
        return {
            "to_date": EXPIRATION - timedelta(days=1)
        }

    raise AssertionError("Unknown test scope.")


IDENTITY_DEFECTS = [
    ("symbol", "INVALID", "symbol"),
    ("symbol", "SPY270108C00720000", "symbol"),
    ("symbol", "spy   270108C00720000", "symbol"),
    ("symbol", "SPY   270109C00720000", "expiration"),
    ("symbol", "SPY   270108P00720000", "type"),
    ("symbol", "SPY   270108C00721000", "strike"),
    ("symbol", "QQQ   270108C00720000", "root"),
    ("strikePrice", 721.0, "strike"),
    ("strikePrice", None, "strike"),
    ("strikePrice", -720.0, "strike"),
    ("strikePrice", float("nan"), "strike"),
    ("putCall", "PUT", "type"),
    ("putCall", True, "type"),
    ("expirationDate", "2027-01-09", "expiration"),
    ("expirationDate", "INVALID", "expiration"),
    ("optionRoot", "QQQ", "root"),
    ("optionRoot", "", "root"),
    ("optionRoot", True, "root"),
    ("multiplier", None, "multiplier"),
    ("multiplier", 0, "multiplier"),
    ("multiplier", -100, "multiplier"),
    ("multiplier", 100.5, "multiplier"),
    ("multiplier", True, "multiplier"),
]


@pytest.mark.parametrize(
    "scope",
    [
        "option_type",
        "expiration_before",
        "expiration_after",
    ],
)
@pytest.mark.parametrize(
    "field,value,error",
    IDENTITY_DEFECTS,
)
def test_excluded_contract_identity_defect_rejected(
    scope,
    field,
    value,
    error,
):
    payload = make_payload()

    contract_entry(payload)[field] = value

    provider = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match=f"(?i){error}",
    ):
        provider.get_option_chain(
            "SPY",
            **scope_parameters(scope),
        )


@pytest.mark.parametrize(
    "scope",
    [
        "option_type",
        "expiration_before",
        "expiration_after",
    ],
)
def test_valid_excluded_contract_accepted(scope):
    provider = make_provider(make_payload())

    chain = provider.get_option_chain(
        "SPY",
        **scope_parameters(scope),
    )

    assert chain.contracts == []


@pytest.mark.parametrize(
    "scope",
    [
        "option_type",
        "expiration_before",
        "expiration_after",
    ],
)
def test_excluded_quote_prices_not_validated(scope):
    payload = make_payload()

    entry = contract_entry(payload)

    entry["bid"] = 20.0
    entry["ask"] = 10.0

    provider = make_provider(payload)

    chain = provider.get_option_chain(
        "SPY",
        **scope_parameters(scope),
    )

    assert chain.contracts == []


@pytest.mark.parametrize(
    "scope",
    [
        "option_type",
        "expiration_before",
        "expiration_after",
    ],
)
def test_excluded_missing_prices_accepted(scope):
    payload = make_payload()

    entry = contract_entry(payload)

    del entry["bid"]
    del entry["ask"]

    provider = make_provider(payload)

    chain = provider.get_option_chain(
        "SPY",
        **scope_parameters(scope),
    )

    assert chain.contracts == []


@pytest.mark.parametrize(
    "field",
    ["optionRoot", "putCall"],
)
@pytest.mark.parametrize(
    "missing",
    [True, False],
)
def test_excluded_optional_metadata_remains_optional(
    field,
    missing,
):
    payload = make_payload()

    entry = contract_entry(payload)

    if missing:
        del entry[field]
    else:
        entry[field] = None

    provider = make_provider(payload)

    chain = provider.get_option_chain(
        "SPY",
        option_type="put",
    )

    assert chain.contracts == []


def test_valid_excluded_adjusted_contract_accepted():
    payload = make_payload()

    entry = contract_entry(payload)

    entry["symbol"] = "SPY1  270108C00720000"
    entry["optionRoot"] = "SPY1"
    entry["nonStandard"] = True
    entry["multiplier"] = 150

    provider = make_provider(payload)

    chain = provider.get_option_chain(
        "SPY",
        option_type="put",
    )

    assert chain.contracts == []


def test_excluded_invalid_exact_strike_rejected():
    payload = make_payload()

    strikes = payload["callExpDateMap"][
        EXPIRATION_KEY
    ]

    entries = strikes.pop("720.0")

    entries[0]["strikePrice"] = 720.0001

    strikes["720.0001"] = entries

    provider = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="(?i)strike",
    ):
        provider.get_option_chain(
            "SPY",
            option_type="put",
        )


def test_excluded_identity_error_precedes_quote_construction(
    monkeypatch,
):
    payload = make_payload()

    call = contract_entry(payload)

    put = deepcopy(call)

    put["symbol"] = "SPY   270108P00720000"
    put["putCall"] = "PUT"

    payload["putExpDateMap"] = {
        EXPIRATION_KEY: {
            "720.0": [put],
        },
    }

    payload["numberOfContracts"] = 2

    # The call is in scope. The corrupted put is excluded.
    put["optionRoot"] = "QQQ"

    constructor = Mock(wraps=schwab.OptionQuote)

    monkeypatch.setattr(
        schwab,
        "OptionQuote",
        constructor,
    )

    provider = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="(?i)root",
    ):
        provider.get_option_chain(
            "SPY",
            option_type="call",
        )

    constructor.assert_not_called()


def test_valid_excluded_payload_not_modified():
    payload = make_payload()

    original = deepcopy(payload)

    provider = make_provider(payload)

    provider.get_option_chain(
        "SPY",
        option_type="put",
    )

    assert payload == original


def test_invalid_excluded_payload_not_modified():
    payload = make_payload()

    contract_entry(payload)["optionRoot"] = "QQQ"

    original = deepcopy(payload)

    provider = make_provider(payload)

    with pytest.raises(SchwabDataError):
        provider.get_option_chain(
            "SPY",
            option_type="put",
        )

    assert payload == original
