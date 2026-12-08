"""Regression tests for Schwab underlying observations."""

from copy import deepcopy
from datetime import datetime, timezone

import pytest

from app.data.providers.schwab_underlying import (
    normalize_underlying_observations,
)
from app.data.underlying_price import (
    UnderlyingPriceBasis,
)


QUOTE_TIME = 1796683133834
TRADE_TIME = 1796683181620

BID_TIME = QUOTE_TIME - 1000
ASK_TIME = QUOTE_TIME


def utc_timestamp(milliseconds):
    return datetime.fromtimestamp(
        milliseconds / 1000,
        tz=timezone.utc,
    )


@pytest.fixture
def payload():
    """Reproduce the observed live option-chain schema."""

    return {
        "symbol": "SPY",
        "status": "SUCCESS",
        "isDelayed": False,
        "isChainTruncated": False,
        "underlyingPrice": 721.96,
        "underlying": {
            "symbol": "SPY",
            "bid": 721.87,
            "ask": 721.96,
            "last": 721.96,
            "mark": 721.87,
            "delayed": False,
            "quoteTime": QUOTE_TIME,
            "tradeTime": TRADE_TIME,
        },
    }


@pytest.fixture
def complete_payload(payload):
    """Synthetic response with independently timed quotes."""

    payload["underlying"].update({
        "bidTime": BID_TIME,
        "askTime": ASK_TIME,
    })

    return payload


def normalize(payload, symbol="SPY"):
    return normalize_underlying_observations(
        payload,
        expected_symbol=symbol,
    )


def by_basis(observations):
    return {
        observation.basis: observation
        for observation in observations
    }


# ============================================================
# Live response compatibility
# ============================================================


def test_observed_live_schema(payload):
    observations = normalize(payload)

    assert len(observations) == 1

    observation = observations[0]

    assert observation.symbol == "SPY"
    assert observation.price == 721.96
    assert observation.source == "schwab"
    assert observation.is_delayed is False

    assert observation.basis == (
        UnderlyingPriceBasis.LAST_TRADE
    )

    assert observation.observed_at == (
        utc_timestamp(TRADE_TIME)
    )


def test_complete_observations(complete_payload):
    observations = normalize(complete_payload)

    assert len(observations) == 2

    midpoint, last = observations

    assert midpoint.basis == (
        UnderlyingPriceBasis.BID_ASK_MIDPOINT
    )

    assert midpoint.price == pytest.approx(721.915)

    assert midpoint.observed_at == (
        utc_timestamp(BID_TIME)
    )

    assert last.basis == (
        UnderlyingPriceBasis.LAST_TRADE
    )

    assert last.price == 721.96

    assert last.observed_at == (
        utc_timestamp(TRADE_TIME)
    )


# ============================================================
# Midpoint timestamp provenance
# ============================================================


@pytest.mark.parametrize(
    "field",
    ["bidTime", "askTime"],
)
def test_missing_side_timestamp(
    complete_payload,
    field,
):
    del complete_payload["underlying"][field]

    observations = normalize(complete_payload)

    assert len(observations) == 1

    assert observations[0].basis == (
        UnderlyingPriceBasis.LAST_TRADE
    )


@pytest.mark.parametrize(
    "bid_time, ask_time",
    [
        (BID_TIME, ASK_TIME),
        (ASK_TIME, BID_TIME),
        (ASK_TIME, ASK_TIME),
    ],
)
def test_older_side_determines_midpoint_timestamp(
    complete_payload,
    bid_time,
    ask_time,
):
    complete_payload["underlying"].update({
        "bidTime": bid_time,
        "askTime": ask_time,
    })

    observations = by_basis(
        normalize(complete_payload)
    )

    midpoint = observations[
        UnderlyingPriceBasis.BID_ASK_MIDPOINT
    ]

    assert midpoint.observed_at == utc_timestamp(
        min(bid_time, ask_time)
    )


def test_aggregate_quote_time_not_used(payload):
    observations = by_basis(normalize(payload))

    assert (
        UnderlyingPriceBasis.BID_ASK_MIDPOINT
        not in observations
    )


def test_aggregate_quote_time_not_required(
    complete_payload,
):
    del complete_payload["underlying"]["quoteTime"]

    assert len(normalize(complete_payload)) == 2


def test_trade_timestamp_not_replaced_by_quote_time(
    complete_payload,
):
    del complete_payload["underlying"]["tradeTime"]

    observations = normalize(complete_payload)

    assert len(observations) == 1

    assert observations[0].basis == (
        UnderlyingPriceBasis.BID_ASK_MIDPOINT
    )


def test_no_timestamp_inference(payload):
    del payload["underlying"]["tradeTime"]

    assert normalize(payload) == ()


# ============================================================
# Invalid market prices
# ============================================================


@pytest.mark.parametrize(
    "field",
    ["bid", "ask", "last"],
)
@pytest.mark.parametrize(
    "value",
    [
        None,
        0,
        -1,
        True,
        False,
        "721.96",
        float("nan"),
        float("inf"),
        float("-inf"),
        [],
        {},
        10 ** 1000,
    ],
)
def test_invalid_price_preserves_other_observation(
    complete_payload,
    field,
    value,
):
    complete_payload["underlying"][field] = value

    observations = normalize(complete_payload)

    assert len(observations) == 1

    expected = (
        UnderlyingPriceBasis.BID_ASK_MIDPOINT
        if field == "last"
        else UnderlyingPriceBasis.LAST_TRADE
    )

    assert observations[0].basis == expected


@pytest.mark.parametrize(
    "field",
    ["bid", "ask", "last"],
)
def test_missing_price(
    complete_payload,
    field,
):
    del complete_payload["underlying"][field]

    assert len(normalize(complete_payload)) == 1


def test_crossed_market_rejects_midpoint(
    complete_payload,
):
    complete_payload["underlying"]["bid"] = 722.0

    observations = normalize(complete_payload)

    assert len(observations) == 1

    assert observations[0].basis == (
        UnderlyingPriceBasis.LAST_TRADE
    )


def test_locked_market_preserved(complete_payload):
    complete_payload["underlying"]["bid"] = 721.96

    observations = by_basis(
        normalize(complete_payload)
    )

    assert observations[
        UnderlyingPriceBasis.BID_ASK_MIDPOINT
    ].price == 721.96


def test_large_finite_midpoint(complete_payload):
    complete_payload["underlying"].update({
        "bid": 1e308,
        "ask": 1.6e308,
    })

    observations = by_basis(
        normalize(complete_payload)
    )

    assert observations[
        UnderlyingPriceBasis.BID_ASK_MIDPOINT
    ].price == pytest.approx(1.3e308)


# ============================================================
# Invalid timestamps
# ============================================================


@pytest.mark.parametrize(
    "field",
    ["bidTime", "askTime", "tradeTime"],
)
@pytest.mark.parametrize(
    "value",
    [
        None,
        0,
        -1,
        True,
        False,
        "1796683181620",
        1796683181620.5,
        float("nan"),
        float("inf"),
        float("-inf"),
        10 ** 1000,
        [],
        {},
    ],
)
def test_invalid_timestamp(
    complete_payload,
    field,
    value,
):
    complete_payload["underlying"][field] = value

    observations = normalize(complete_payload)

    assert len(observations) == 1

    expected = (
        UnderlyingPriceBasis.BID_ASK_MIDPOINT
        if field == "tradeTime"
        else UnderlyingPriceBasis.LAST_TRADE
    )

    assert observations[0].basis == expected


def test_old_trade_timestamp_preserved(payload):
    payload["underlying"]["tradeTime"] = (
        TRADE_TIME - 86400000
    )

    observation = normalize(payload)[0]

    assert observation.observed_at == utc_timestamp(
        TRADE_TIME - 86400000
    )


def test_future_trade_timestamp_preserved(payload):
    payload["underlying"]["tradeTime"] = (
        TRADE_TIME + 86400000
    )

    observation = normalize(payload)[0]

    assert observation.observed_at == utc_timestamp(
        TRADE_TIME + 86400000
    )


# ============================================================
# Symbol identity
# ============================================================


@pytest.mark.parametrize(
    "symbol",
    ["spy", " SPY ", "SpY"],
)
def test_expected_symbol_normalization(
    payload,
    symbol,
):
    assert normalize(payload, symbol)[0].symbol == "SPY"


def test_provider_symbol_normalization(payload):
    payload["symbol"] = " spy "
    payload["underlying"]["symbol"] = "spy"

    assert normalize(payload)[0].symbol == "SPY"


@pytest.mark.parametrize(
    "value",
    ["QQQ", "", " ", None, True, 123],
)
def test_chain_symbol_mismatch(payload, value):
    payload["symbol"] = value

    assert normalize(payload) == ()


@pytest.mark.parametrize(
    "value",
    ["QQQ", "", " ", None, True, 123],
)
def test_nested_symbol_mismatch(payload, value):
    payload["underlying"]["symbol"] = value

    assert normalize(payload) == ()


def test_missing_chain_symbol(payload):
    del payload["symbol"]

    assert normalize(payload) == ()


def test_missing_nested_symbol(payload):
    del payload["underlying"]["symbol"]

    assert normalize(payload) == ()


@pytest.mark.parametrize(
    "symbol",
    ["", " ", None, True, 123, []],
)
def test_invalid_expected_symbol(payload, symbol):
    with pytest.raises(ValueError):
        normalize(payload, symbol)


# ============================================================
# Delay status
# ============================================================


@pytest.mark.parametrize(
    "value",
    [True, False, None],
)
def test_delay_status_preserved(
    complete_payload,
    value,
):
    complete_payload["underlying"]["delayed"] = value

    observations = normalize(complete_payload)

    assert len(observations) == 2

    for observation in observations:
        assert observation.is_delayed is value


@pytest.mark.parametrize(
    "value",
    ["false", "true", 0, 1, [], {}],
)
def test_invalid_delay_status_remains_unknown(
    payload,
    value,
):
    payload["underlying"]["delayed"] = value

    assert normalize(payload)[0].is_delayed is None


def test_missing_delay_not_inferred_from_chain(payload):
    del payload["underlying"]["delayed"]

    assert payload["isDelayed"] is False

    assert normalize(payload)[0].is_delayed is None


def test_independent_chain_and_underlying_delay(payload):
    payload["isDelayed"] = True

    assert normalize(payload)[0].is_delayed is False


# ============================================================
# Missing and malformed data
# ============================================================


@pytest.mark.parametrize(
    "value",
    [None, [], "", 123, True],
)
def test_invalid_underlying_object(payload, value):
    payload["underlying"] = value

    assert normalize(payload) == ()


def test_missing_underlying_object(payload):
    del payload["underlying"]

    assert normalize(payload) == ()


@pytest.mark.parametrize(
    "value",
    [None, [], "", 123, True],
)
def test_invalid_top_level_payload(value):
    with pytest.raises(ValueError):
        normalize(value)


def test_reference_price_not_used(payload):
    payload["underlyingPrice"] = 999.0

    observation = normalize(payload)[0]

    assert observation.price == 721.96


def test_mark_price_not_used(payload):
    payload["underlying"]["mark"] = 999.0

    observation = normalize(payload)[0]

    assert observation.price == 721.96


def test_reference_price_not_required(payload):
    del payload["underlyingPrice"]

    assert len(normalize(payload)) == 1


def test_no_fallback_to_reference_price(payload):
    del payload["underlying"]["last"]

    assert normalize(payload) == ()


def test_input_payload_not_modified(complete_payload):
    original = deepcopy(complete_payload)

    normalize(complete_payload)

    assert complete_payload == original


def test_observation_order_is_deterministic(
    complete_payload,
):
    first = normalize(complete_payload)
    second = normalize(complete_payload)

    assert first == second
    assert isinstance(first, tuple)
