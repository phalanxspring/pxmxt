"""Regression tests for raw option price classification."""

import json

import pytest

from app.data.option_ingestion import (
    OptionQuoteRejectionReason as Reason,
)
from app.data.quote_validation import assess_option_prices


SYMBOL = "NVDA  270115C00135000"


@pytest.mark.parametrize(
    "bid, ask, expected_bid, expected_ask",
    [
        (9.30, 9.35, 9.30, 9.35),
        (9.35, 9.35, 9.35, 9.35),
        (0, 0, 0.0, 0.0),
        (0, 0.05, 0.0, 0.05),
        (1, 2, 1.0, 2.0),
        ("9.30", "9.35", 9.30, 9.35),
        (" 1.0 ", "2.0", 1.0, 2.0),
        ("1e-2", "2e-2", 0.01, 0.02),
        (-0.0, 0.0, 0.0, 0.0),
    ],
)
def test_valid_prices(
    bid,
    ask,
    expected_bid,
    expected_ask,
):
    result = assess_option_prices(bid, ask)

    assert result.eligible
    assert result.reasons == ()
    assert result.bid == expected_bid
    assert result.ask == expected_ask


SIDE_CASES = [
    (None, "missing", None),
    (True, "invalid", None),
    (False, "invalid", None),
    ("", "invalid", None),
    (" ", "invalid", None),
    ("invalid", "invalid", None),
    ([], "invalid", None),
    ({}, "invalid", None),
    (object(), "invalid", None),
    (b"1.0", "invalid", None),
    (-1, "negative", -1.0),
    (-0.01, "negative", -0.01),
    ("-1.5", "negative", -1.5),
    (float("nan"), "nonfinite", None),
    (float("inf"), "nonfinite", None),
    (float("-inf"), "nonfinite", None),
    ("NaN", "nonfinite", None),
    ("Infinity", "nonfinite", None),
    ("-Infinity", "nonfinite", None),
    ("1e999", "nonfinite", None),
    (10**400, "nonfinite", None),
]


@pytest.mark.parametrize(
    "value, category, observed",
    SIDE_CASES,
)
def test_invalid_bid(value, category, observed):
    result = assess_option_prices(value, 2.0)

    assert not result.eligible
    assert result.reasons == (
        Reason(f"{category}_bid"),
    )
    assert result.bid == observed
    assert result.ask == 2.0

    rejection = result.to_rejection(SYMBOL)

    assert rejection.observed_bid == observed
    assert rejection.observed_ask == 2.0
    assert rejection.reasons == result.reasons


@pytest.mark.parametrize(
    "value, category, observed",
    SIDE_CASES,
)
def test_invalid_ask(value, category, observed):
    result = assess_option_prices(1.0, value)

    assert not result.eligible
    assert result.reasons == (
        Reason(f"{category}_ask"),
    )
    assert result.bid == 1.0
    assert result.ask == observed

    rejection = result.to_rejection(SYMBOL)

    assert rejection.observed_bid == 1.0
    assert rejection.observed_ask == observed
    assert rejection.reasons == result.reasons


@pytest.mark.parametrize(
    "bid, ask",
    [
        (9.35, 9.30),
        (1.0, 0.0),
        (0.02, 0.01),
        ("2.0", "1.0"),
    ],
)
def test_crossed_market(bid, ask):
    result = assess_option_prices(bid, ask)

    assert not result.eligible
    assert result.reasons == (
        Reason.CROSSED_MARKET,
    )

    rejection = result.to_rejection(SYMBOL)

    assert rejection.contract_symbol == SYMBOL
    assert rejection.observed_bid == float(bid)
    assert rejection.observed_ask == float(ask)


@pytest.mark.parametrize(
    "bid, ask, expected",
    [
        (
            None,
            None,
            (Reason.MISSING_BID, Reason.MISSING_ASK),
        ),
        (
            True,
            False,
            (Reason.INVALID_BID, Reason.INVALID_ASK),
        ),
        (
            -1,
            -2,
            (Reason.NEGATIVE_BID, Reason.NEGATIVE_ASK),
        ),
        (
            float("nan"),
            float("inf"),
            (
                Reason.NONFINITE_BID,
                Reason.NONFINITE_ASK,
            ),
        ),
        (
            None,
            -1,
            (Reason.MISSING_BID, Reason.NEGATIVE_ASK),
        ),
        (
            -1,
            "invalid",
            (Reason.NEGATIVE_BID, Reason.INVALID_ASK),
        ),
        (
            "invalid",
            float("inf"),
            (Reason.INVALID_BID, Reason.NONFINITE_ASK),
        ),
    ],
)
def test_multiple_defects(bid, ask, expected):
    result = assess_option_prices(bid, ask)

    assert not result.eligible
    assert result.reasons == expected

    rejection = result.to_rejection(SYMBOL)

    assert rejection.reasons == expected


def test_negative_ask_is_not_classified_as_crossed():
    result = assess_option_prices(2.0, -1.0)

    assert result.reasons == (Reason.NEGATIVE_ASK,)


def test_valid_quote_cannot_be_quarantined():
    result = assess_option_prices(1.0, 2.0)

    with pytest.raises(ValueError, match="eligible"):
        result.to_rejection(SYMBOL)


@pytest.mark.parametrize(
    "bid, ask",
    [
        (float("nan"), float("inf")),
        (None, -1.0),
        (9.35, 9.30),
        (True, "invalid"),
    ],
)
def test_rejection_is_json_safe(bid, ask):
    result = assess_option_prices(bid, ask)

    rejection = result.to_rejection(SYMBOL)

    payload = rejection.model_dump(mode="json")

    encoded = json.dumps(
        payload,
        allow_nan=False,
    )

    assert json.loads(encoded) == payload


def test_repeated_assessments_are_deterministic():
    first = assess_option_prices(None, -1)
    second = assess_option_prices(None, -1)

    assert first == second


def test_classifier_does_not_mutate_input():
    bid = [1.0]
    ask = {"price": 2.0}

    result = assess_option_prices(bid, ask)

    assert not result.eligible
    assert bid == [1.0]
    assert ask == {"price": 2.0}
