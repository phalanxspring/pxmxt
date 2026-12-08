"""Schwab provider quote quarantine integration tests."""

from copy import deepcopy
import json
from datetime import date

import pytest

from app.data.option_ingestion import (
    OptionQuoteRejectionReason as Reason,
)
from app.data.providers.schwab import SchwabDataError
from app.data.options import OptionChain

from test_schwab_response_integrity import (
    make_chain_payload,
    make_provider,
    contract_entry,
)


CALL_SYMBOL = "SPY   270108C00720000"
PUT_SYMBOL = "SPY   270108P00720000"


def make_mixed_payload():
    payload = make_chain_payload()

    put = deepcopy(contract_entry(payload))

    put["symbol"] = PUT_SYMBOL
    put["putCall"] = "PUT"

    payload["putExpDateMap"] = {
        "2027-01-08:32": {
            "720.0": [put],
        },
    }

    payload["numberOfContracts"] = 2

    return payload


def get_chain(payload, **kwargs):
    provider, _ = make_provider(payload)
    return provider.get_option_chain("SPY", **kwargs)


def assert_accounting(
    chain,
    *,
    raw,
    excluded,
    normalized,
    quarantined,
):
    report = chain.ingestion_report

    assert report is not None
    assert report.raw_contract_count == raw
    assert report.excluded_contract_count == excluded
    assert report.normalized_contract_count == normalized
    assert report.quarantined_contract_count == quarantined

    assert len(chain.contracts) == normalized

    assert raw == excluded + normalized + quarantined

    return report


def test_valid_chain_has_ingestion_report():
    chain = get_chain(make_chain_payload())

    report = assert_accounting(
        chain,
        raw=1,
        excluded=0,
        normalized=1,
        quarantined=0,
    )

    assert report.provider_reported_contract_count == 1
    assert report.rejected_quotes == ()


PRICE_DEFECTS = [
    (11.0, 10.0, (Reason.CROSSED_MARKET,)),
    (None, 10.0, (Reason.MISSING_BID,)),
    (10.0, None, (Reason.MISSING_ASK,)),
    (None, None, (
        Reason.MISSING_BID,
        Reason.MISSING_ASK,
    )),
    (-1.0, 10.0, (Reason.NEGATIVE_BID,)),
    (10.0, -1.0, (Reason.NEGATIVE_ASK,)),
    (True, 10.0, (Reason.INVALID_BID,)),
    (10.0, False, (Reason.INVALID_ASK,)),
    ("invalid", 10.0, (Reason.INVALID_BID,)),
    (10.0, "invalid", (Reason.INVALID_ASK,)),
    ([], 10.0, (Reason.INVALID_BID,)),
    (10.0, {}, (Reason.INVALID_ASK,)),
    (float("nan"), 10.0, (Reason.NONFINITE_BID,)),
    (10.0, float("inf"), (Reason.NONFINITE_ASK,)),
    (float("-inf"), 10.0, (Reason.NONFINITE_BID,)),
    (10.0, "1e999", (Reason.NONFINITE_ASK,)),
    (-1.0, None, (
        Reason.NEGATIVE_BID,
        Reason.MISSING_ASK,
    )),
]


@pytest.mark.parametrize(
    "bid,ask,reasons",
    PRICE_DEFECTS,
)
def test_defective_quote_quarantined(
    bid,
    ask,
    reasons,
):
    payload = make_mixed_payload()

    entry = contract_entry(payload)

    entry["bid"] = bid
    entry["ask"] = ask

    chain = get_chain(payload)

    report = assert_accounting(
        chain,
        raw=2,
        excluded=0,
        normalized=1,
        quarantined=1,
    )

    assert chain.contracts[0].contract.contract_symbol == PUT_SYMBOL

    rejection = report.rejected_quotes[0]

    assert rejection.contract_symbol == CALL_SYMBOL
    assert rejection.reasons == reasons


@pytest.mark.parametrize("field", ["bid", "ask"])
def test_absent_price_quarantined(field):
    payload = make_chain_payload()

    del contract_entry(payload)[field]

    chain = get_chain(payload)

    report = assert_accounting(
        chain,
        raw=1,
        excluded=0,
        normalized=0,
        quarantined=1,
    )

    assert report.rejected_quotes[0].reasons == (
        Reason(f"missing_{field}"),
    )


@pytest.mark.parametrize(
    "bid,ask",
    [
        (10.0, 10.1),
        (10.0, 10.0),
        (0.0, 0.0),
        (0.0, 0.05),
        ("10.0", "10.1"),
    ],
)
def test_valid_prices_preserved(bid, ask):
    payload = make_chain_payload()

    entry = contract_entry(payload)

    entry["bid"] = bid
    entry["ask"] = ask

    chain = get_chain(payload)

    assert_accounting(
        chain,
        raw=1,
        excluded=0,
        normalized=1,
        quarantined=0,
    )

    assert chain.contracts[0].bid == float(bid)
    assert chain.contracts[0].ask == float(ask)


def test_crossed_prices_not_repaired():
    payload = make_chain_payload()

    entry = contract_entry(payload)

    entry["bid"] = 11.0
    entry["ask"] = 10.0
    entry["mark"] = 10.5
    entry["last"] = 10.5

    chain = get_chain(payload)

    report = assert_accounting(
        chain,
        raw=1,
        excluded=0,
        normalized=0,
        quarantined=1,
    )

    rejection = report.rejected_quotes[0]

    assert rejection.observed_bid == 11.0
    assert rejection.observed_ask == 10.0


def test_excluded_defective_quote_not_quarantined():
    payload = make_mixed_payload()

    entry = contract_entry(payload)

    entry["bid"] = 11.0
    entry["ask"] = 10.0

    chain = get_chain(
        payload,
        option_type="put",
    )

    assert_accounting(
        chain,
        raw=2,
        excluded=1,
        normalized=1,
        quarantined=0,
    )


def test_excluded_expiration_accounting():
    chain = get_chain(
        make_mixed_payload(),
        from_date=date(2027, 1, 9),
    )

    assert_accounting(
        chain,
        raw=2,
        excluded=2,
        normalized=0,
        quarantined=0,
    )


def test_all_contracts_quarantined():
    payload = make_mixed_payload()

    contract_entry(payload)["bid"] = 100.0

    put = payload["putExpDateMap"][
        "2027-01-08:32"
    ]["720.0"][0]

    put["ask"] = None

    chain = get_chain(payload)

    report = assert_accounting(
        chain,
        raw=2,
        excluded=0,
        normalized=0,
        quarantined=2,
    )

    assert {
        item.contract_symbol
        for item in report.rejected_quotes
    } == {CALL_SYMBOL, PUT_SYMBOL}


def test_empty_chain_accounting():
    payload = make_chain_payload()

    payload["callExpDateMap"] = {}
    payload["putExpDateMap"] = {}
    payload["numberOfContracts"] = 0

    chain = get_chain(payload)

    assert_accounting(
        chain,
        raw=0,
        excluded=0,
        normalized=0,
        quarantined=0,
    )


def test_missing_provider_count_preserved():
    payload = make_chain_payload()

    del payload["numberOfContracts"]

    chain = get_chain(payload)

    report = assert_accounting(
        chain,
        raw=1,
        excluded=0,
        normalized=1,
        quarantined=0,
    )

    assert report.provider_reported_contract_count is None


def test_identity_corruption_remains_fatal():
    payload = make_chain_payload()

    entry = contract_entry(payload)

    entry["optionRoot"] = "QQQ"
    entry["bid"] = 100.0

    with pytest.raises(
        SchwabDataError,
        match="(?i)root",
    ):
        get_chain(payload)


def test_count_mismatch_remains_fatal():
    payload = make_chain_payload()

    payload["numberOfContracts"] = 2
    contract_entry(payload)["bid"] = 100.0

    with pytest.raises(SchwabDataError):
        get_chain(payload)


def test_quarantine_does_not_mutate_payload():
    payload = make_mixed_payload()

    contract_entry(payload)["bid"] = 100.0

    original = deepcopy(payload)

    get_chain(payload)

    assert payload == original


def test_quarantine_serialization_round_trip():
    payload = make_mixed_payload()

    contract_entry(payload)["bid"] = float("nan")

    chain = get_chain(payload)

    serialized = chain.model_dump(mode="json")

    encoded = json.dumps(
        serialized,
        allow_nan=False,
    )

    restored = OptionChain.model_validate_json(encoded)

    assert restored == chain


def test_ingestion_report_is_response_local():
    payload = make_chain_payload()

    provider, _ = make_provider(payload)

    contract_entry(payload)["bid"] = 100.0

    first = provider.get_option_chain("SPY")

    contract_entry(payload)["bid"] = 10.0

    second = provider.get_option_chain("SPY")

    assert first.ingestion_report.quarantined_contract_count == 1
    assert second.ingestion_report.quarantined_contract_count == 0

    assert len(first.contracts) == 0
    assert len(second.contracts) == 1
