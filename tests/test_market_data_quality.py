"""Regression tests for market-data quality enforcement."""

from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone

import pytest

from app.data.chain_metadata import OptionChainMetadata
from app.data.market_data_quality import (
    MarketDataQualityConfig,
    MarketDataRejectionReason as Reason,
    evaluate_chain_quality,
    evaluate_quote_quality,
    evaluate_underlying_observation,
)
from app.data.options import (
    OptionChain,
    OptionContract,
    OptionQuote,
)
from app.data.underlying_price import (
    UnderlyingPriceBasis,
    UnderlyingPriceObservation,
)


NOW = datetime(
    2026, 12, 7, 22, 40,
    tzinfo=timezone.utc,
)


def make_observation(
    *,
    age=5,
    price=721.96,
    symbol="SPY",
    basis=UnderlyingPriceBasis.LAST_TRADE,
    delayed=False,
    source="test",
):
    return UnderlyingPriceObservation(
        symbol=symbol,
        price=price,
        observed_at=NOW - timedelta(seconds=age),
        basis=basis,
        source=source,
        is_delayed=delayed,
    )


def make_chain(
    *,
    observations=None,
    delayed=False,
    truncated=False,
    underlying_delayed=False,
    age=1,
    reference_price=725.0,
):
    if observations is None:
        observations = (make_observation(),)

    return OptionChain(
        underlying_symbol="SPY",
        underlying_price=reference_price,
        as_of=NOW - timedelta(seconds=age),
        contracts=[],
        metadata=OptionChainMetadata(
            is_delayed=delayed,
            is_truncated=truncated,
            underlying_is_delayed=underlying_delayed,
        ),
        underlying_observations=observations,
    )


def make_quote(*, age=5):
    contract = OptionContract(
        underlying_symbol="SPY",
        contract_symbol="SPY_TEST_PUT",
        option_type="put",
        strike=700,
        expiration=NOW.date() + timedelta(days=30),
    )

    return OptionQuote(
        contract=contract,
        bid=1.0,
        ask=1.1,
        quote_timestamp=NOW - timedelta(seconds=age),
    )


def evaluate_chain(chain, **overrides):
    arguments = {"evaluated_at": NOW}
    arguments.update(overrides)

    return evaluate_chain_quality(
        chain,
        **arguments,
    )


def evaluate_observation(observation, **overrides):
    arguments = {
        "expected_symbol": "SPY",
        "evaluated_at": NOW,
    }

    arguments.update(overrides)

    return evaluate_underlying_observation(
        observation,
        **arguments,
    )


def evaluate_quote(quote, **overrides):
    arguments = {"evaluated_at": NOW}
    arguments.update(overrides)

    return evaluate_quote_quality(
        quote,
        **arguments,
    )


# ============================================================
# Configuration
# ============================================================


CONFIG_FIELDS = (
    "max_chain_age_seconds",
    "max_underlying_age_seconds",
    "max_option_quote_age_seconds",
)


def test_default_configuration():
    config = MarketDataQualityConfig()

    for field in CONFIG_FIELDS:
        assert getattr(config, field) == 30.0


@pytest.mark.parametrize("field", CONFIG_FIELDS)
@pytest.mark.parametrize("value", [0, 1, 0.5, 30, 300])
def test_valid_configuration(field, value):
    config = MarketDataQualityConfig(
        **{field: value}
    )

    assert getattr(config, field) == value


@pytest.mark.parametrize("field", CONFIG_FIELDS)
@pytest.mark.parametrize(
    "value",
    [
        -1,
        -0.001,
        True,
        False,
        None,
        "30",
        [],
        {},
        float("nan"),
        float("inf"),
        float("-inf"),
        10 ** 1000,
    ],
)
def test_invalid_configuration(field, value):
    with pytest.raises(ValueError, match=field):
        MarketDataQualityConfig(
            **{field: value}
        )


def test_configuration_is_immutable():
    config = MarketDataQualityConfig()

    with pytest.raises(FrozenInstanceError):
        config.max_chain_age_seconds = 60


# ============================================================
# Underlying observation quality
# ============================================================


@pytest.mark.parametrize(
    "age, expected, reasons",
    [
        (0, True, ()),
        (0.001, True, ()),
        (5, True, ()),
        (29.999, True, ()),
        (30, True, ()),
        (30.001, False, (
            Reason.UNDERLYING_OBSERVATION_STALE,
        )),
        (60, False, (
            Reason.UNDERLYING_OBSERVATION_STALE,
        )),
        (-0.001, False, (
            Reason.UNDERLYING_OBSERVATION_FUTURE,
        )),
        (-1, False, (
            Reason.UNDERLYING_OBSERVATION_FUTURE,
        )),
    ],
)
def test_observation_age_boundaries(
    age,
    expected,
    reasons,
):
    result = evaluate_observation(
        make_observation(age=age)
    )

    assert result.eligible is expected
    assert result.reasons == reasons
    assert result.age_seconds == pytest.approx(age)


@pytest.mark.parametrize(
    "delayed, expected, reasons",
    [
        (False, True, ()),
        (True, False, (
            Reason.UNDERLYING_OBSERVATION_DELAYED,
        )),
        (None, False, (
            Reason.UNDERLYING_OBSERVATION_DELAY_UNKNOWN,
        )),
    ],
)
def test_observation_delay_status(
    delayed,
    expected,
    reasons,
):
    result = evaluate_observation(
        make_observation(delayed=delayed)
    )

    assert result.eligible is expected
    assert result.reasons == reasons


def test_midpoint_not_yet_supported():
    result = evaluate_observation(
        make_observation(
            basis=UnderlyingPriceBasis.BID_ASK_MIDPOINT,
        )
    )

    assert not result.eligible

    assert result.reasons == (
        Reason.UNDERLYING_OBSERVATION_UNSUPPORTED_BASIS,
    )


def test_observation_symbol_mismatch():
    result = evaluate_observation(
        make_observation(symbol="QQQ")
    )

    assert not result.eligible

    assert result.reasons == (
        Reason.UNDERLYING_OBSERVATION_SYMBOL_MISMATCH,
    )


@pytest.mark.parametrize(
    "symbol",
    ["spy", " SPY ", "SpY"],
)
def test_expected_symbol_normalization(symbol):
    result = evaluate_observation(
        make_observation(),
        expected_symbol=symbol,
    )

    assert result.eligible


@pytest.mark.parametrize(
    "symbol",
    ["", " ", None, True, 123, []],
)
def test_invalid_expected_symbol(symbol):
    with pytest.raises(ValueError):
        evaluate_observation(
            make_observation(),
            expected_symbol=symbol,
        )


def test_multiple_observation_rejection_reasons():
    observation = make_observation(
        symbol="QQQ",
        delayed=True,
        age=60,
        basis=UnderlyingPriceBasis.BID_ASK_MIDPOINT,
    )

    result = evaluate_observation(observation)

    assert result.reasons == (
        Reason.UNDERLYING_OBSERVATION_SYMBOL_MISMATCH,
        Reason.UNDERLYING_OBSERVATION_DELAYED,
        Reason.UNDERLYING_OBSERVATION_UNSUPPORTED_BASIS,
        Reason.UNDERLYING_OBSERVATION_STALE,
    )


def test_observation_custom_freshness_limit():
    config = MarketDataQualityConfig(
        max_underlying_age_seconds=10,
    )

    result = evaluate_observation(
        make_observation(age=11),
        config=config,
    )

    assert not result.eligible

    assert result.reasons == (
        Reason.UNDERLYING_OBSERVATION_STALE,
    )


def test_observation_result_is_immutable():
    result = evaluate_observation(
        make_observation()
    )

    with pytest.raises(FrozenInstanceError):
        result.age_seconds = 100


# ============================================================
# Chain integrity
# ============================================================


def test_valid_chain():
    chain = make_chain()

    result = evaluate_chain(chain)

    assert result.eligible
    assert result.reasons == ()
    assert result.symbol == "SPY"
    assert result.evaluated_at == NOW
    assert result.chain_age_seconds == 1
    assert result.selected_price == 721.96

    assert (
        result.selected_observation
        == chain.underlying_observations[0]
    )


def test_reference_price_is_not_selected():
    result = evaluate_chain(
        make_chain(reference_price=999.0)
    )

    assert result.selected_price == 721.96


@pytest.mark.parametrize(
    "field, value, reason",
    [
        (
            "delayed",
            True,
            Reason.CHAIN_DELAYED,
        ),
        (
            "delayed",
            None,
            Reason.CHAIN_DELAY_UNKNOWN,
        ),
        (
            "truncated",
            True,
            Reason.CHAIN_TRUNCATED,
        ),
        (
            "truncated",
            None,
            Reason.CHAIN_TRUNCATION_UNKNOWN,
        ),
        (
            "underlying_delayed",
            True,
            Reason.UNDERLYING_DELAYED,
        ),
        (
            "underlying_delayed",
            None,
            Reason.UNDERLYING_DELAY_UNKNOWN,
        ),
    ],
)
def test_chain_metadata_rejection(
    field,
    value,
    reason,
):
    result = evaluate_chain(
        make_chain(**{field: value})
    )

    assert not result.eligible
    assert result.selected_price is None
    assert result.selected_observation is None
    assert result.reasons == (reason,)

    assert result.observation_results[0].eligible


@pytest.mark.parametrize(
    "age, expected, reasons",
    [
        (0, True, ()),
        (1, True, ()),
        (29.999, True, ()),
        (30, True, ()),
        (30.001, False, (Reason.CHAIN_STALE,)),
        (60, False, (Reason.CHAIN_STALE,)),
        (-0.001, False, (
            Reason.CHAIN_TIMESTAMP_FUTURE,
        )),
        (-1, False, (
            Reason.CHAIN_TIMESTAMP_FUTURE,
        )),
    ],
)
def test_chain_age_boundaries(
    age,
    expected,
    reasons,
):
    result = evaluate_chain(
        make_chain(age=age)
    )

    assert result.eligible is expected
    assert result.reasons == reasons
    assert result.chain_age_seconds == pytest.approx(age)


def test_multiple_chain_rejection_reasons():
    chain = make_chain(
        delayed=True,
        truncated=True,
        underlying_delayed=None,
        age=60,
        observations=(),
    )

    result = evaluate_chain(chain)

    assert result.reasons == (
        Reason.CHAIN_DELAYED,
        Reason.CHAIN_TRUNCATED,
        Reason.UNDERLYING_DELAY_UNKNOWN,
        Reason.CHAIN_STALE,
        Reason.UNDERLYING_OBSERVATIONS_MISSING,
        Reason.NO_ELIGIBLE_UNDERLYING_OBSERVATION,
    )

    assert not result.eligible


def test_chain_custom_freshness_limit():
    config = MarketDataQualityConfig(
        max_chain_age_seconds=5,
    )

    result = evaluate_chain(
        make_chain(age=6),
        config=config,
    )

    assert result.reasons == (
        Reason.CHAIN_STALE,
    )


def test_empty_chain_can_have_valid_market_data():
    chain = make_chain()

    assert chain.contracts == []

    result = evaluate_chain(chain)

    assert result.eligible


# ============================================================
# Underlying observation selection
# ============================================================


def test_missing_observations():
    result = evaluate_chain(
        make_chain(observations=())
    )

    assert not result.eligible
    assert result.selected_price is None
    assert result.observation_results == ()

    assert result.reasons == (
        Reason.UNDERLYING_OBSERVATIONS_MISSING,
        Reason.NO_ELIGIBLE_UNDERLYING_OBSERVATION,
    )


@pytest.mark.parametrize(
    "observation",
    [
        make_observation(age=60),
        make_observation(age=-1),
        make_observation(delayed=True),
        make_observation(delayed=None),
        make_observation(
            basis=UnderlyingPriceBasis.BID_ASK_MIDPOINT,
        ),
    ],
)
def test_no_eligible_observation(observation):
    result = evaluate_chain(
        make_chain(observations=(observation,))
    )

    assert not result.eligible
    assert result.selected_price is None

    assert result.reasons == (
        Reason.NO_ELIGIBLE_UNDERLYING_OBSERVATION,
    )

    assert not result.observation_results[0].eligible


@pytest.mark.parametrize("reverse", [False, True])
def test_newest_eligible_observation_selected(reverse):
    older = make_observation(
        age=20,
        price=720.0,
    )

    newer = make_observation(
        age=5,
        price=721.96,
    )

    observations = (older, newer)

    if reverse:
        observations = observations[::-1]

    result = evaluate_chain(
        make_chain(observations=observations)
    )

    assert result.eligible
    assert result.selected_observation == newer


@pytest.mark.parametrize(
    "invalid",
    [
        make_observation(age=60),
        make_observation(age=-1),
        make_observation(delayed=True),
        make_observation(delayed=None),
        make_observation(
            basis=UnderlyingPriceBasis.BID_ASK_MIDPOINT,
        ),
    ],
)
def test_invalid_observation_does_not_replace_valid(
    invalid,
):
    valid = make_observation(
        price=720.0,
    )

    result = evaluate_chain(
        make_chain(
            observations=(invalid, valid),
        )
    )

    assert result.eligible
    assert result.selected_observation == valid

    assert not result.observation_results[0].eligible
    assert result.observation_results[1].eligible


@pytest.mark.parametrize("reverse", [False, True])
def test_conflicting_latest_prices_rejected(reverse):
    observations = (
        make_observation(age=5, price=720.0),
        make_observation(age=5, price=721.96),
    )

    if reverse:
        observations = observations[::-1]

    result = evaluate_chain(
        make_chain(observations=observations)
    )

    assert not result.eligible
    assert result.selected_price is None

    assert result.reasons == (
        Reason.UNDERLYING_OBSERVATION_CONFLICT,
        Reason.NO_ELIGIBLE_UNDERLYING_OBSERVATION,
    )


def test_identical_observations_accepted():
    observation = make_observation()

    result = evaluate_chain(
        make_chain(
            observations=(observation, observation),
        )
    )

    assert result.eligible
    assert result.selected_observation == observation


@pytest.mark.parametrize("reverse", [False, True])
def test_equal_price_source_tie_is_deterministic(reverse):
    first = make_observation(source="alpha")
    second = make_observation(source="zulu")

    observations = (first, second)

    if reverse:
        observations = observations[::-1]

    result = evaluate_chain(
        make_chain(observations=observations)
    )

    assert result.eligible
    assert result.selected_observation == first


def test_older_conflicting_prices_do_not_override_latest():
    observations = (
        make_observation(age=20, price=710.0),
        make_observation(age=20, price=715.0),
        make_observation(age=5, price=721.96),
    )

    result = evaluate_chain(
        make_chain(observations=observations)
    )

    assert result.eligible
    assert result.selected_price == 721.96


def test_chain_result_is_immutable():
    result = evaluate_chain(make_chain())

    with pytest.raises(FrozenInstanceError):
        result.selected_observation = None


# ============================================================
# Option quote quality
# ============================================================


@pytest.mark.parametrize(
    "age, expected, reasons",
    [
        (0, True, ()),
        (5, True, ()),
        (29.999, True, ()),
        (30, True, ()),
        (30.001, False, (Reason.OPTION_QUOTE_STALE,)),
        (60, False, (Reason.OPTION_QUOTE_STALE,)),
        (-0.001, False, (Reason.OPTION_QUOTE_FUTURE,)),
        (-1, False, (Reason.OPTION_QUOTE_FUTURE,)),
    ],
)
def test_quote_age_boundaries(
    age,
    expected,
    reasons,
):
    result = evaluate_quote(
        make_quote(age=age)
    )

    assert result.eligible is expected
    assert result.reasons == reasons
    assert result.age_seconds == pytest.approx(age)

    assert result.contract_symbol == "SPY_TEST_PUT"


def test_quote_custom_freshness_limit():
    config = MarketDataQualityConfig(
        max_option_quote_age_seconds=10,
    )

    result = evaluate_quote(
        make_quote(age=11),
        config=config,
    )

    assert result.reasons == (
        Reason.OPTION_QUOTE_STALE,
    )


def test_quote_result_is_immutable():
    result = evaluate_quote(make_quote())

    with pytest.raises(FrozenInstanceError):
        result.age_seconds = 100


# ============================================================
# Independent freshness configuration
# ============================================================


def test_freshness_limits_are_independent():
    config = MarketDataQualityConfig(
        max_chain_age_seconds=1,
        max_underlying_age_seconds=10,
        max_option_quote_age_seconds=20,
    )

    chain = make_chain(
        age=1,
        observations=(
            make_observation(age=10),
        ),
    )

    assert evaluate_chain(
        chain,
        config=config,
    ).eligible

    assert evaluate_quote(
        make_quote(age=20),
        config=config,
    ).eligible

    assert not evaluate_quote(
        make_quote(age=21),
        config=config,
    ).eligible


def test_zero_age_limits():
    config = MarketDataQualityConfig(
        max_chain_age_seconds=0,
        max_underlying_age_seconds=0,
        max_option_quote_age_seconds=0,
    )

    chain = make_chain(
        age=0,
        observations=(
            make_observation(age=0),
        ),
    )

    assert evaluate_chain(
        chain,
        config=config,
    ).eligible

    assert evaluate_quote(
        make_quote(age=0),
        config=config,
    ).eligible

    assert not evaluate_quote(
        make_quote(age=0.001),
        config=config,
    ).eligible


# ============================================================
# Evaluation time and invalid inputs
# ============================================================


EVALUATORS = (
    (evaluate_chain, make_chain()),
    (evaluate_observation, make_observation()),
    (evaluate_quote, make_quote()),
)


@pytest.mark.parametrize("evaluate, value", EVALUATORS)
@pytest.mark.parametrize(
    "invalid_time",
    [None, True, 123, "2026-12-07", []],
)
def test_invalid_evaluation_time(
    evaluate,
    value,
    invalid_time,
):
    with pytest.raises(TypeError):
        evaluate(
            value,
            evaluated_at=invalid_time,
        )


@pytest.mark.parametrize("evaluate, value", EVALUATORS)
def test_naive_evaluation_time(evaluate, value):
    with pytest.raises(ValueError, match="timezone"):
        evaluate(
            value,
            evaluated_at=NOW.replace(tzinfo=None),
        )


@pytest.mark.parametrize("evaluate, value", EVALUATORS)
def test_non_utc_evaluation_time(evaluate, value):
    local_time = NOW.astimezone(
        timezone(timedelta(hours=-10))
    )

    result = evaluate(
        value,
        evaluated_at=local_time,
    )

    assert result.eligible

    if hasattr(result, "evaluated_at"):
        assert result.evaluated_at == NOW
        assert result.evaluated_at.tzinfo == timezone.utc


@pytest.mark.parametrize("evaluate, value", EVALUATORS)
@pytest.mark.parametrize(
    "config",
    [None, {}, True, "invalid"],
)
def test_invalid_configuration_type(
    evaluate,
    value,
    config,
):
    with pytest.raises(TypeError):
        evaluate(value, config=config)


@pytest.mark.parametrize("evaluate, value", EVALUATORS)
@pytest.mark.parametrize(
    "invalid",
    [None, {}, [], True, 123],
)
def test_invalid_domain_input(
    evaluate,
    value,
    invalid,
):
    with pytest.raises(TypeError):
        evaluate(invalid)


def test_evaluation_does_not_modify_chain():
    chain = make_chain()

    original = chain.model_dump()

    evaluate_chain(chain)

    assert chain.model_dump() == original


def test_evaluation_is_repeatable():
    chain = make_chain()

    first = evaluate_chain(chain)
    second = evaluate_chain(chain)

    assert first == second
