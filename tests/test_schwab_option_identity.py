"""Schwab option identifier integrity regression tests."""

from copy import deepcopy
from datetime import date
from unittest.mock import Mock

import pytest

from app.data.contract_eligibility import (
    ContractRejectionReason,
    evaluate_contract_eligibility,
)
from app.data.providers import (
    SchwabDataError,
    SchwabMarketDataProvider,
)
from app.data.services.market_data import (
    MarketDataService,
    MarketDataServiceError,
)


EXPIRATION = date(2027, 1, 8)
EXPIRATION_KEY = "2027-01-08:32"
TIMESTAMP = 1796681004129


def make_payload():
    return {
        "symbol": "SPY",
        "status": "SUCCESS",
        "underlyingPrice": 720.70,
        "isDelayed": False,
        "isChainTruncated": False,
        "numberOfContracts": 1,
        "underlying": {
            "symbol": "SPY",
            "delayed": False,
            "last": 720.70,
            "tradeTime": TIMESTAMP,
            "quoteTime": TIMESTAMP,
        },
        "callExpDateMap": {
            EXPIRATION_KEY: {
                "720.0": [
                    {
                        "symbol": "SPY   270108C00720000",
                        "putCall": "CALL",
                        "strikePrice": 720.0,
                        "expirationDate": "2027-01-08",
                        "multiplier": 100,
                        "bid": 10.0,
                        "ask": 10.1,
                        "totalVolume": 500,
                        "openInterest": 2000,
                        "volatility": 20.0,
                        "quoteTimeInLong": TIMESTAMP,
                        "nonStandard": False,
                        "mini": False,
                        "exerciseType": "A",
                        "settlementType": "P",
                        "optionRoot": "SPY",
                        "optionDeliverablesList": [
                            {
                                "symbol": "SPY",
                                "assetType": "STOCK",
                                "deliverableUnits": 100,
                                "currencyType": None,
                            },
                        ],
                    },
                ],
            },
        },
        "putExpDateMap": {},
    }


def contract_entry(payload):
    return payload["callExpDateMap"][
        EXPIRATION_KEY
    ]["720.0"][0]


def make_provider(payload):
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = payload

    client = Mock()
    client.get_option_chain.return_value = response

    return SchwabMarketDataProvider(client)


def retrieve_contract(payload):
    provider = make_provider(payload)

    chain = provider.get_option_chain("SPY")

    assert len(chain.contracts) == 1

    return chain.contracts[0].contract


def set_strike(payload, strike, encoded):
    strikes = payload["callExpDateMap"][
        EXPIRATION_KEY
    ]

    entries = strikes.pop("720.0")
    entry = entries[0]

    entry["strikePrice"] = strike
    entry["symbol"] = (
        f"SPY   270108C{encoded}"
    )

    strikes[str(strike)] = entries


# ============================================================
# Valid contract identities
# ============================================================


def test_valid_standard_call():
    contract = retrieve_contract(make_payload())

    assert contract.contract_symbol == (
        "SPY   270108C00720000"
    )
    assert contract.expiration == EXPIRATION
    assert contract.option_type == "call"
    assert contract.strike == 720.0

    assert evaluate_contract_eligibility(
        contract
    ).eligible


def test_valid_standard_put():
    payload = make_payload()
    entry = contract_entry(payload)

    entry["symbol"] = "SPY   270108P00720000"
    entry["putCall"] = "PUT"

    payload["putExpDateMap"] = (
        payload["callExpDateMap"]
    )
    payload["callExpDateMap"] = {}

    contract = retrieve_contract(payload)

    assert contract.option_type == "put"
    assert contract.strike == 720.0


@pytest.mark.parametrize(
    "strike, encoded",
    [
        (720.5, "00720500"),
        (720.25, "00720250"),
        (720.125, "00720125"),
        (720.001, "00720001"),
        (0.001, "00000001"),
    ],
)
def test_exact_fractional_strike_accepted(
    strike,
    encoded,
):
    payload = make_payload()

    set_strike(payload, strike, encoded)

    contract = retrieve_contract(payload)

    assert contract.strike == strike


# ============================================================
# Malformed identifiers
# ============================================================


@pytest.mark.parametrize(
    "symbol",
    [
        "INVALID",
        "SPY270108C00720000",
        "SPY  270108C00720000",
        "SPY    270108C00720000",
        "SPY   270108C00720000 ",
        "spy   270108C00720000",
        "SPY   270108c00720000",
        "SPY   270108X00720000",
        "SPY   270108C00720A00",
        "SPY   270108C00000000",
        "SPY   270229C00720000",
        "SPY   271308C00720000",
        "SPY   270108C００７２００００",
    ],
)
def test_malformed_identifier_rejected(symbol):
    payload = make_payload()

    contract_entry(payload)["symbol"] = symbol

    with pytest.raises(
        SchwabDataError,
        match="(?i)symbol",
    ):
        retrieve_contract(payload)


# ============================================================
# Encoded expiration consistency
# ============================================================


@pytest.mark.parametrize(
    "encoded",
    [
        "270107",
        "270109",
        "270115",
        "280108",
    ],
)
def test_encoded_expiration_mismatch_rejected(
    encoded,
):
    payload = make_payload()

    contract_entry(payload)["symbol"] = (
        f"SPY   {encoded}C00720000"
    )

    with pytest.raises(
        SchwabDataError,
        match="(?i)expiration",
    ):
        retrieve_contract(payload)


# ============================================================
# Encoded option type consistency
# ============================================================


def test_encoded_put_in_call_map_rejected():
    payload = make_payload()

    contract_entry(payload)["symbol"] = (
        "SPY   270108P00720000"
    )

    with pytest.raises(
        SchwabDataError,
        match="(?i)type",
    ):
        retrieve_contract(payload)


def test_encoded_call_in_put_map_rejected():
    payload = make_payload()

    contract_entry(payload)["putCall"] = "PUT"

    payload["putExpDateMap"] = (
        payload["callExpDateMap"]
    )
    payload["callExpDateMap"] = {}

    with pytest.raises(
        SchwabDataError,
        match="(?i)type",
    ):
        retrieve_contract(payload)


@pytest.mark.parametrize(
    "value",
    [None, "missing"],
)
def test_missing_putcall_cannot_hide_mismatch(value):
    payload = make_payload()
    entry = contract_entry(payload)

    entry["symbol"] = "SPY   270108P00720000"

    if value == "missing":
        del entry["putCall"]
    else:
        entry["putCall"] = None

    with pytest.raises(
        SchwabDataError,
        match="(?i)type",
    ):
        retrieve_contract(payload)


# ============================================================
# Encoded strike consistency
# ============================================================


@pytest.mark.parametrize(
    "encoded",
    [
        "00719000",
        "00721000",
        "00720001",
        "00719999",
        "00720500",
    ],
)
def test_encoded_strike_mismatch_rejected(encoded):
    payload = make_payload()

    contract_entry(payload)["symbol"] = (
        f"SPY   270108C{encoded}"
    )

    with pytest.raises(
        SchwabDataError,
        match="(?i)strike",
    ):
        retrieve_contract(payload)


@pytest.mark.parametrize(
    "strike",
    [
        720.0001,
        720.00001,
        720.000001,
        719.9999,
    ],
)
def test_sub_thousandth_strike_not_rounded(strike):
    payload = make_payload()

    set_strike(
        payload,
        strike,
        "00720000",
    )

    with pytest.raises(
        SchwabDataError,
        match="(?i)strike",
    ):
        retrieve_contract(payload)


# ============================================================
# Encoded root consistency
# ============================================================


@pytest.mark.parametrize(
    "root",
    [
        "QQQ",
        "AAPL",
        "SPY1",
    ],
)
def test_encoded_root_mismatch_rejected(root):
    payload = make_payload()

    contract_entry(payload)["symbol"] = (
        f"{root:<6}270108C00720000"
    )

    with pytest.raises(
        SchwabDataError,
        match="(?i)root",
    ):
        retrieve_contract(payload)


@pytest.mark.parametrize(
    "root",
    ["SPY", "spy", " Spy "],
)
def test_equivalent_root_metadata_accepted(root):
    payload = make_payload()

    contract_entry(payload)["optionRoot"] = root

    contract = retrieve_contract(payload)

    assert contract.metadata.option_root == "SPY"


@pytest.mark.parametrize(
    "root",
    ["", " ", True, False, 123, [], {}],
)
def test_invalid_supplied_root_rejected(root):
    payload = make_payload()

    contract_entry(payload)["optionRoot"] = root

    with pytest.raises(
        SchwabDataError,
        match="(?i)root",
    ):
        retrieve_contract(payload)


@pytest.mark.parametrize(
    "missing",
    [True, False],
)
def test_unknown_root_metadata_not_inferred(missing):
    payload = make_payload()
    entry = contract_entry(payload)

    if missing:
        del entry["optionRoot"]
    else:
        entry["optionRoot"] = None

    contract = retrieve_contract(payload)

    assert contract.metadata.option_root is None

    result = evaluate_contract_eligibility(
        contract
    )

    assert not result.eligible

    assert (
        ContractRejectionReason.OPTION_ROOT_UNKNOWN
        in result.reasons
    )


# ============================================================
# Adjusted contract preservation
# ============================================================


def test_valid_adjusted_identifier_preserved():
    payload = make_payload()
    entry = contract_entry(payload)

    entry["symbol"] = "SPY1  270108C00720000"
    entry["optionRoot"] = "SPY1"
    entry["nonStandard"] = True

    contract = retrieve_contract(payload)

    assert contract.contract_symbol == (
        "SPY1  270108C00720000"
    )

    assert contract.metadata.option_root == "SPY1"
    assert contract.metadata.non_standard is True

    result = evaluate_contract_eligibility(
        contract
    )

    assert not result.eligible

    assert (
        ContractRejectionReason.NON_STANDARD
        in result.reasons
    )


def test_adjusted_root_mismatch_rejected():
    payload = make_payload()
    entry = contract_entry(payload)

    entry["symbol"] = "SPY1  270108C00720000"
    entry["optionRoot"] = "SPY2"
    entry["nonStandard"] = True

    with pytest.raises(
        SchwabDataError,
        match="(?i)root",
    ):
        retrieve_contract(payload)


# ============================================================
# Service and mutation boundaries
# ============================================================


def test_service_wraps_contract_identity_error():
    payload = make_payload()

    contract_entry(payload)["symbol"] = (
        "SPY   270108C00721000"
    )

    service = MarketDataService(
        make_provider(payload)
    )

    with pytest.raises(
        MarketDataServiceError,
    ) as error:
        service.get_option_chain("SPY")

    assert isinstance(
        error.value.__cause__,
        SchwabDataError,
    )


def test_valid_payload_not_modified():
    payload = make_payload()
    original = deepcopy(payload)

    retrieve_contract(payload)

    assert payload == original


def test_invalid_payload_not_modified():
    payload = make_payload()

    contract_entry(payload)["symbol"] = (
        "SPY   270108C00721000"
    )

    original = deepcopy(payload)

    with pytest.raises(SchwabDataError):
        retrieve_contract(payload)

    assert payload == original
