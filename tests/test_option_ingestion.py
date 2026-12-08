"""Regression tests for option-chain ingestion diagnostics."""

import pytest
from pydantic import ValidationError

from app.data.option_ingestion import (
    OptionQuoteRejectionReason as Reason,
    RejectedOptionQuote,
    OptionChainIngestionReport,
)


SYMBOL = "NVDA  270115C00135000"


def make_rejection(**overrides):
    values = {
        "contract_symbol": SYMBOL,
        "reasons": (Reason.CROSSED_MARKET,),
        "observed_bid": 9.35,
        "observed_ask": 9.30,
    }
    values.update(overrides)
    return RejectedOptionQuote(**values)


def make_report(**overrides):
    values = {
        "provider_reported_contract_count": 30,
        "raw_contract_count": 30,
        "excluded_contract_count": 0,
        "normalized_contract_count": 29,
        "rejected_quotes": (make_rejection(),),
    }
    values.update(overrides)
    return OptionChainIngestionReport(**values)


def test_valid_crossed_market():
    result = make_rejection()

    assert result.contract_symbol == SYMBOL
    assert result.reasons == (Reason.CROSSED_MARKET,)
    assert result.observed_bid == 9.35
    assert result.observed_ask == 9.30


def test_contract_symbol_normalization():
    result = make_rejection(
        contract_symbol="  " + SYMBOL.lower() + "  ",
    )

    assert result.contract_symbol == SYMBOL


@pytest.mark.parametrize(
    "symbol",
    ["", " ", None, 123, True, [], {}],
)
def test_invalid_contract_symbol(symbol):
    with pytest.raises(ValidationError):
        make_rejection(contract_symbol=symbol)


@pytest.mark.parametrize(
    "reasons",
    [
        (),
        (Reason.CROSSED_MARKET, Reason.CROSSED_MARKET),
        ("unknown_reason",),
        None,
    ],
)
def test_invalid_rejection_reasons(reasons):
    with pytest.raises(ValidationError):
        make_rejection(reasons=reasons)


@pytest.mark.parametrize(
    ("bid", "ask"),
    [
        (9.30, 9.35),
        (9.35, 9.35),
        (0.0, 0.0),
        (-1.0, 0.0),
        (1.0, -1.0),
        (None, 9.30),
        (9.35, None),
        (None, None),
    ],
)
def test_invalid_crossed_market(bid, ask):
    with pytest.raises(ValidationError):
        make_rejection(
            observed_bid=bid,
            observed_ask=ask,
        )


@pytest.mark.parametrize(
    "field",
    ["observed_bid", "observed_ask"],
)
@pytest.mark.parametrize(
    "value",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
        "9.35",
        True,
        [],
        {},
    ],
)
def test_invalid_observed_price(field, value):
    with pytest.raises(ValidationError):
        make_rejection(**{field: value})


@pytest.mark.parametrize(
    "reason",
    [
        Reason.MISSING_BID,
        Reason.MISSING_ASK,
        Reason.INVALID_BID,
        Reason.INVALID_ASK,
        Reason.NONFINITE_BID,
        Reason.NONFINITE_ASK,
    ],
)
def test_unavailable_observed_prices(reason):
    result = make_rejection(
        reasons=(reason,),
        observed_bid=None,
        observed_ask=None,
    )

    assert result.reasons == (reason,)


def test_negative_bid_rejection():
    result = make_rejection(
        reasons=(Reason.NEGATIVE_BID,),
        observed_bid=-1.0,
        observed_ask=1.0,
    )

    assert result.observed_bid == -1.0


def test_negative_ask_rejection():
    result = make_rejection(
        reasons=(Reason.NEGATIVE_ASK,),
        observed_bid=1.0,
        observed_ask=-1.0,
    )

    assert result.observed_ask == -1.0


def test_multiple_rejection_reasons():
    result = make_rejection(
        reasons=(Reason.MISSING_BID, Reason.MISSING_ASK),
        observed_bid=None,
        observed_ask=None,
    )

    assert len(result.reasons) == 2


def test_rejection_is_immutable():
    result = make_rejection()

    with pytest.raises(ValidationError):
        result.observed_bid = 10.0


def test_rejection_rejects_extra_fields():
    with pytest.raises(ValidationError):
        make_rejection(unexpected=True)


def test_rejection_json_round_trip():
    original = make_rejection()

    restored = RejectedOptionQuote.model_validate_json(
        original.model_dump_json(),
    )

    assert restored == original


def test_valid_ingestion_accounting():
    report = make_report()

    assert report.raw_contract_count == 30
    assert report.in_scope_contract_count == 30
    assert report.normalized_contract_count == 29
    assert report.quarantined_contract_count == 1


def test_excluded_contract_accounting():
    report = make_report(
        excluded_contract_count=5,
        normalized_contract_count=24,
    )

    assert report.in_scope_contract_count == 25
    assert report.quarantined_contract_count == 1


def test_unknown_provider_reported_count():
    report = make_report(
        provider_reported_contract_count=None,
    )

    assert report.raw_contract_count == 30
    assert report.provider_reported_contract_count is None


@pytest.mark.parametrize("count", [0, 29, 31, 100])
def test_provider_count_mismatch(count):
    with pytest.raises(ValidationError):
        make_report(
            provider_reported_contract_count=count,
        )


@pytest.mark.parametrize(
    "overrides",
    [
        {"normalized_contract_count": 28},
        {"normalized_contract_count": 30},
        {"excluded_contract_count": 1},
        {"excluded_contract_count": 31},
        {"rejected_quotes": ()},
    ],
)
def test_inconsistent_accounting(overrides):
    with pytest.raises(ValidationError):
        make_report(**overrides)


@pytest.mark.parametrize(
    "field",
    [
        "provider_reported_contract_count",
        "raw_contract_count",
        "excluded_contract_count",
        "normalized_contract_count",
    ],
)
@pytest.mark.parametrize(
    "value",
    [-1, True, False, 30.0, "30", [], {}],
)
def test_invalid_contract_counts(field, value):
    with pytest.raises(ValidationError):
        make_report(**{field: value})


def test_empty_chain():
    report = make_report(
        provider_reported_contract_count=0,
        raw_contract_count=0,
        excluded_contract_count=0,
        normalized_contract_count=0,
        rejected_quotes=(),
    )

    assert report.in_scope_contract_count == 0
    assert report.quarantined_contract_count == 0


def test_all_contracts_excluded():
    report = make_report(
        excluded_contract_count=30,
        normalized_contract_count=0,
        rejected_quotes=(),
    )

    assert report.in_scope_contract_count == 0


def test_all_contracts_quarantined():
    report = make_report(
        provider_reported_contract_count=1,
        raw_contract_count=1,
        normalized_contract_count=0,
    )

    assert report.in_scope_contract_count == 1
    assert report.quarantined_contract_count == 1


def test_no_quarantined_contracts():
    report = make_report(
        normalized_contract_count=30,
        rejected_quotes=(),
    )

    assert report.quarantined_contract_count == 0


def test_duplicate_rejected_contracts():
    with pytest.raises(ValidationError):
        make_report(
            normalized_contract_count=28,
            rejected_quotes=(
                make_rejection(),
                make_rejection(),
            ),
        )


def test_duplicate_normalized_symbols():
    with pytest.raises(ValidationError):
        make_report(
            normalized_contract_count=28,
            rejected_quotes=(
                make_rejection(),
                make_rejection(
                    contract_symbol=SYMBOL.lower(),
                ),
            ),
        )


def test_distinct_rejected_contracts():
    report = make_report(
        normalized_contract_count=28,
        rejected_quotes=(
            make_rejection(),
            make_rejection(
                contract_symbol="NVDA  270115P00135000",
            ),
        ),
    )

    assert report.quarantined_contract_count == 2


def test_report_is_immutable():
    report = make_report()

    with pytest.raises(ValidationError):
        report.raw_contract_count = 31


def test_report_rejects_extra_fields():
    with pytest.raises(ValidationError):
        make_report(unexpected=True)


def test_report_json_round_trip():
    original = make_report()

    restored = OptionChainIngestionReport.model_validate_json(
        original.model_dump_json(),
    )

    assert restored == original
    assert restored.in_scope_contract_count == 30
    assert restored.quarantined_contract_count == 1


def test_report_serializes_rejection_reason():
    report = make_report()
    payload = report.model_dump(mode="json")

    assert payload["rejected_quotes"][0]["reasons"] == [
        "crossed_market",
    ]
