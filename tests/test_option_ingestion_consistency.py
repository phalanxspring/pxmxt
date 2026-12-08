"""Adversarial tests for ingestion rejection consistency."""

import pytest
from pydantic import ValidationError

from app.data.option_ingestion import (
    OptionQuoteRejectionReason as Reason,
    RejectedOptionQuote,
)


SYMBOL = "NVDA  270115C00135000"


def make_rejection(reasons, bid=None, ask=None):
    return RejectedOptionQuote(
        contract_symbol=SYMBOL,
        reasons=reasons,
        observed_bid=bid,
        observed_ask=ask,
    )


BID_UNAVAILABLE = (
    Reason.MISSING_BID,
    Reason.INVALID_BID,
    Reason.NONFINITE_BID,
)

ASK_UNAVAILABLE = (
    Reason.MISSING_ASK,
    Reason.INVALID_ASK,
    Reason.NONFINITE_ASK,
)


@pytest.mark.parametrize("reason", BID_UNAVAILABLE)
@pytest.mark.parametrize("bid", [0.0, 1.0, -1.0])
def test_unavailable_bid_cannot_have_observed_value(reason, bid):
    with pytest.raises(ValidationError):
        make_rejection((reason,), bid=bid)


@pytest.mark.parametrize("reason", ASK_UNAVAILABLE)
@pytest.mark.parametrize("ask", [0.0, 1.0, -1.0])
def test_unavailable_ask_cannot_have_observed_value(reason, ask):
    with pytest.raises(ValidationError):
        make_rejection((reason,), ask=ask)


@pytest.mark.parametrize("bid", [None, 0.0, 1.0])
def test_negative_bid_requires_negative_value(bid):
    with pytest.raises(ValidationError):
        make_rejection(
            (Reason.NEGATIVE_BID,),
            bid=bid,
        )


@pytest.mark.parametrize("ask", [None, 0.0, 1.0])
def test_negative_ask_requires_negative_value(ask):
    with pytest.raises(ValidationError):
        make_rejection(
            (Reason.NEGATIVE_ASK,),
            ask=ask,
        )


@pytest.mark.parametrize(
    "reasons",
    [
        (Reason.MISSING_BID, Reason.INVALID_BID),
        (Reason.MISSING_BID, Reason.NONFINITE_BID),
        (Reason.INVALID_BID, Reason.NONFINITE_BID),
        (Reason.MISSING_ASK, Reason.INVALID_ASK),
        (Reason.MISSING_ASK, Reason.NONFINITE_ASK),
        (Reason.INVALID_ASK, Reason.NONFINITE_ASK),
    ],
)
def test_conflicting_same_side_reasons(reasons):
    with pytest.raises(ValidationError):
        make_rejection(reasons)


@pytest.mark.parametrize(
    "reason",
    BID_UNAVAILABLE + ASK_UNAVAILABLE,
)
def test_crossed_market_cannot_include_unavailable_side(reason):
    with pytest.raises(ValidationError):
        make_rejection(
            (Reason.CROSSED_MARKET, reason),
            bid=9.35,
            ask=9.30,
        )


@pytest.mark.parametrize(
    "reason",
    [Reason.NEGATIVE_BID, Reason.NEGATIVE_ASK],
)
def test_crossed_market_cannot_include_negative_side(reason):
    with pytest.raises(ValidationError):
        make_rejection(
            (Reason.CROSSED_MARKET, reason),
            bid=9.35,
            ask=9.30,
        )


def test_unreported_negative_bid():
    with pytest.raises(ValidationError):
        make_rejection(
            (Reason.MISSING_ASK,),
            bid=-1.0,
        )


def test_unreported_negative_ask():
    with pytest.raises(ValidationError):
        make_rejection(
            (Reason.MISSING_BID,),
            ask=-1.0,
        )


@pytest.mark.parametrize("reason", BID_UNAVAILABLE)
def test_valid_unavailable_bid(reason):
    result = make_rejection(
        (reason,),
        bid=None,
        ask=1.0,
    )

    assert result.observed_bid is None
    assert result.observed_ask == 1.0


@pytest.mark.parametrize("reason", ASK_UNAVAILABLE)
def test_valid_unavailable_ask(reason):
    result = make_rejection(
        (reason,),
        bid=1.0,
        ask=None,
    )

    assert result.observed_bid == 1.0
    assert result.observed_ask is None


@pytest.mark.parametrize("bid_reason", BID_UNAVAILABLE)
@pytest.mark.parametrize("ask_reason", ASK_UNAVAILABLE)
def test_independent_unavailable_sides(bid_reason, ask_reason):
    result = make_rejection(
        (bid_reason, ask_reason),
    )

    assert len(result.reasons) == 2


def test_both_prices_negative():
    result = make_rejection(
        (Reason.NEGATIVE_BID, Reason.NEGATIVE_ASK),
        bid=-2.0,
        ask=-1.0,
    )

    assert result.observed_bid == -2.0
    assert result.observed_ask == -1.0


def test_missing_bid_and_negative_ask():
    result = make_rejection(
        (Reason.MISSING_BID, Reason.NEGATIVE_ASK),
        ask=-1.0,
    )

    assert len(result.reasons) == 2


def test_negative_bid_and_missing_ask():
    result = make_rejection(
        (Reason.NEGATIVE_BID, Reason.MISSING_ASK),
        bid=-1.0,
    )

    assert len(result.reasons) == 2


def test_valid_crossed_market():
    result = make_rejection(
        (Reason.CROSSED_MARKET,),
        bid=9.35,
        ask=9.30,
    )

    assert result.reasons == (Reason.CROSSED_MARKET,)
