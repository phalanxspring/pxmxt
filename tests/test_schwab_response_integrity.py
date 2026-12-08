"""Schwab equity and option-chain response integrity tests."""

from copy import deepcopy
from unittest.mock import Mock

import pytest

from app.data.providers import (
    SchwabDataError,
    SchwabMarketDataProvider,
)
from app.data.services.market_data import (
    MarketDataService,
    MarketDataServiceError,
)


TIMESTAMP = 1796681004129
EXPIRATION = "2027-01-08"
EXPIRATION_KEY = f"{EXPIRATION}:32"


def make_quote_payload():
    return {
        "SPY": {
            "symbol": "SPY",
            "assetMainType": "EQUITY",
            "realtime": True,
            "quote": {
                "bidPrice": 720.62,
                "askPrice": 720.85,
                "lastPrice": 720.70,
                "quoteTime": TIMESTAMP,
            },
        },
    }


def make_chain_payload():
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
                        "symbol": (
                            "SPY   270108C00720000"
                        ),
                        "putCall": "CALL",
                        "strikePrice": 720.0,
                        "expirationDate": EXPIRATION,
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


def make_provider(payload):
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = payload

    client = Mock()
    client.get_quote.return_value = response
    client.get_option_chain.return_value = response

    return SchwabMarketDataProvider(client), client


def contract_entry(payload):
    return payload["callExpDateMap"][
        EXPIRATION_KEY
    ]["720.0"][0]


# ============================================================
# Equity response identity
# ============================================================


def test_valid_equity_identity():
    provider, client = make_provider(
        make_quote_payload()
    )

    quote = provider.get_underlying_quote(" spy ")

    assert quote.symbol == "SPY"

    client.get_quote.assert_called_once_with("SPY")


@pytest.mark.parametrize(
    "value",
    ["SPY", "spy", " Spy "],
)
def test_equivalent_equity_identity(value):
    payload = make_quote_payload()
    payload["SPY"]["symbol"] = value

    provider, _ = make_provider(payload)

    assert (
        provider.get_underlying_quote("SPY").symbol
        == "SPY"
    )


@pytest.mark.parametrize(
    "value",
    ["QQQ", "AAPL", "", " ", None, True, 123, [], {}],
)
def test_invalid_equity_identity_rejected(value):
    payload = make_quote_payload()
    payload["SPY"]["symbol"] = value

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="symbol",
    ):
        provider.get_underlying_quote("SPY")


def test_missing_equity_identity_rejected():
    payload = make_quote_payload()
    del payload["SPY"]["symbol"]

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="symbol",
    ):
        provider.get_underlying_quote("SPY")


def test_equity_response_key_mismatch_rejected():
    payload = make_quote_payload()
    payload["QQQ"] = payload.pop("SPY")

    provider, _ = make_provider(payload)

    with pytest.raises(SchwabDataError):
        provider.get_underlying_quote("SPY")


# ============================================================
# Option-chain response identity
# ============================================================


def test_valid_chain_identity():
    provider, _ = make_provider(
        make_chain_payload()
    )

    chain = provider.get_option_chain("SPY")

    assert chain.underlying_symbol == "SPY"
    assert len(chain.contracts) == 1


@pytest.mark.parametrize(
    "value",
    ["SPY", "spy", " Spy "],
)
def test_equivalent_chain_identity(value):
    payload = make_chain_payload()
    payload["symbol"] = value

    provider, _ = make_provider(payload)

    chain = provider.get_option_chain("SPY")

    assert chain.underlying_symbol == "SPY"


@pytest.mark.parametrize(
    "value",
    ["QQQ", "AAPL", "", " ", None, True, 123, [], {}],
)
def test_invalid_chain_identity_rejected(value):
    payload = make_chain_payload()
    payload["symbol"] = value

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="symbol",
    ):
        provider.get_option_chain("SPY")


def test_missing_chain_identity_rejected():
    payload = make_chain_payload()
    del payload["symbol"]

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="symbol",
    ):
        provider.get_option_chain("SPY")


# ============================================================
# Option-chain response status
# ============================================================


def test_successful_chain_status():
    provider, _ = make_provider(
        make_chain_payload()
    )

    assert len(
        provider.get_option_chain("SPY").contracts
    ) == 1


@pytest.mark.parametrize(
    "value",
    [
        "FAILED",
        "ERROR",
        "PARTIAL",
        "UNKNOWN",
        "",
        " ",
        None,
        True,
        False,
        200,
        [],
        {},
    ],
)
def test_unsuccessful_chain_status_rejected(value):
    payload = make_chain_payload()
    payload["status"] = value

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="status",
    ):
        provider.get_option_chain("SPY")


def test_missing_chain_status_rejected():
    payload = make_chain_payload()
    del payload["status"]

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="status",
    ):
        provider.get_option_chain("SPY")


def test_successful_empty_chain_preserved():
    payload = make_chain_payload()

    payload["callExpDateMap"] = {}
    payload["putExpDateMap"] = {}
    payload["numberOfContracts"] = 0

    provider, _ = make_provider(payload)

    assert (
        provider.get_option_chain("SPY").contracts
        == []
    )


# ============================================================
# Nested underlying identity
# ============================================================


@pytest.mark.parametrize(
    "value",
    ["SPY", "spy", " Spy "],
)
def test_equivalent_nested_identity(value):
    payload = make_chain_payload()
    payload["underlying"]["symbol"] = value

    provider, _ = make_provider(payload)

    chain = provider.get_option_chain("SPY")

    assert len(chain.underlying_observations) == 1


@pytest.mark.parametrize(
    "value",
    ["QQQ", "AAPL", "", " ", None, True, 123, [], {}],
)
def test_invalid_nested_identity_rejected(value):
    payload = make_chain_payload()
    payload["underlying"]["symbol"] = value

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="symbol",
    ):
        provider.get_option_chain("SPY")


def test_missing_nested_symbol_rejected():
    payload = make_chain_payload()
    del payload["underlying"]["symbol"]

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="symbol",
    ):
        provider.get_option_chain("SPY")


def test_missing_nested_underlying_preserved():
    payload = make_chain_payload()
    del payload["underlying"]

    provider, _ = make_provider(payload)

    chain = provider.get_option_chain("SPY")

    assert chain.underlying_observations == ()
    assert chain.metadata.underlying_is_delayed is None


# ============================================================
# Contract identifier integrity
# ============================================================


@pytest.mark.parametrize(
    "value",
    ["", " ", None, True, 123, [], {}],
)
def test_invalid_contract_identifier_rejected(value):
    payload = make_chain_payload()
    contract_entry(payload)["symbol"] = value

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="symbol",
    ):
        provider.get_option_chain("SPY")


def test_missing_contract_identifier_rejected():
    payload = make_chain_payload()
    del contract_entry(payload)["symbol"]

    provider, _ = make_provider(payload)

    with pytest.raises(
        SchwabDataError,
        match="symbol",
    ):
        provider.get_option_chain("SPY")


def test_adjusted_contract_identifier_preserved():
    payload = make_chain_payload()
    entry = contract_entry(payload)

    entry["symbol"] = "SPY1  270108C00720000"
    entry["optionRoot"] = "SPY1"
    entry["nonStandard"] = True

    provider, _ = make_provider(payload)

    chain = provider.get_option_chain("SPY")

    contract = chain.contracts[0].contract

    assert (
        contract.contract_symbol
        == "SPY1  270108C00720000"
    )
    assert contract.metadata.non_standard is True


# ============================================================
# Service error boundaries
# ============================================================


def test_service_wraps_equity_identity_error():
    payload = make_quote_payload()
    payload["SPY"]["symbol"] = "QQQ"

    provider, _ = make_provider(payload)
    service = MarketDataService(provider)

    with pytest.raises(
        MarketDataServiceError,
    ) as error:
        service.get_underlying_quote("SPY")

    assert isinstance(
        error.value.__cause__,
        SchwabDataError,
    )


def test_service_wraps_chain_identity_error():
    payload = make_chain_payload()
    payload["symbol"] = "QQQ"

    provider, _ = make_provider(payload)
    service = MarketDataService(provider)

    with pytest.raises(
        MarketDataServiceError,
    ) as error:
        service.get_option_chain("SPY")

    assert isinstance(
        error.value.__cause__,
        SchwabDataError,
    )


def test_service_wraps_chain_status_error():
    payload = make_chain_payload()
    payload["status"] = "FAILED"

    provider, _ = make_provider(payload)
    service = MarketDataService(provider)

    with pytest.raises(
        MarketDataServiceError,
    ) as error:
        service.get_option_chain("SPY")

    assert isinstance(
        error.value.__cause__,
        SchwabDataError,
    )


@pytest.mark.parametrize(
    "kind",
    ["quote", "chain"],
)
def test_valid_response_not_modified(kind):
    payload = (
        make_quote_payload()
        if kind == "quote"
        else make_chain_payload()
    )

    original = deepcopy(payload)

    provider, _ = make_provider(payload)

    if kind == "quote":
        provider.get_underlying_quote("SPY")
    else:
        provider.get_option_chain("SPY")

    assert payload == original
