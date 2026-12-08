"""Tests for opportunity discovery quality failures."""

from datetime import datetime, timezone

import pytest

from app.data.chain_metadata import OptionChainMetadata
from app.data.market_data_quality import (
    MarketDataRejectionReason as Reason,
    evaluate_chain_quality,
)
from app.data.options import OptionChain
from app.data.underlying_price import (
    UnderlyingPriceBasis,
    UnderlyingPriceObservation,
)
from app.services.opportunity_quality import (
    OpportunityMarketDataQualityError,
)


NOW = datetime(
    2026, 12, 7, 22, 40,
    tzinfo=timezone.utc,
)


def make_chain(
    *,
    delayed=False,
    truncated=False,
    observations=True,
):
    observation = UnderlyingPriceObservation(
        symbol="SPY",
        price=721.96,
        observed_at=NOW,
        basis=UnderlyingPriceBasis.LAST_TRADE,
        source="test",
        is_delayed=False,
    )

    return OptionChain(
        underlying_symbol="SPY",
        underlying_price=725.0,
        as_of=NOW,
        contracts=[],
        metadata=OptionChainMetadata(
            is_delayed=delayed,
            is_truncated=truncated,
            underlying_is_delayed=False,
        ),
        underlying_observations=(
            (observation,) if observations else ()
        ),
    )


def assess(chain):
    return evaluate_chain_quality(
        chain,
        evaluated_at=NOW,
    )


def test_quality_error_is_runtime_error():
    result = assess(make_chain(delayed=True))

    error = OpportunityMarketDataQualityError(result)

    assert isinstance(error, RuntimeError)


def test_quality_error_retains_original_result():
    result = assess(make_chain(delayed=True))

    error = OpportunityMarketDataQualityError(result)

    assert error.result is result


@pytest.mark.parametrize(
    "delayed,truncated,expected_reason",
    [
        (True, False, Reason.CHAIN_DELAYED),
        (None, False, Reason.CHAIN_DELAY_UNKNOWN),
        (False, True, Reason.CHAIN_TRUNCATED),
        (False, None, Reason.CHAIN_TRUNCATION_UNKNOWN),
    ],
)
def test_quality_error_includes_rejection_reason(
    delayed,
    truncated,
    expected_reason,
):
    result = assess(
        make_chain(
            delayed=delayed,
            truncated=truncated,
        )
    )

    error = OpportunityMarketDataQualityError(result)

    assert expected_reason in error.result.reasons
    assert expected_reason.value in str(error)


def test_quality_error_retains_multiple_reasons():
    result = assess(
        make_chain(
            delayed=True,
            truncated=True,
            observations=False,
        )
    )

    error = OpportunityMarketDataQualityError(result)

    assert result.reasons == (
        Reason.CHAIN_DELAYED,
        Reason.CHAIN_TRUNCATED,
        Reason.UNDERLYING_OBSERVATIONS_MISSING,
        Reason.NO_ELIGIBLE_UNDERLYING_OBSERVATION,
    )

    for reason in result.reasons:
        assert reason.value in str(error)


def test_quality_error_preserves_observation_diagnostics():
    result = assess(make_chain(delayed=True))

    error = OpportunityMarketDataQualityError(result)

    assert len(error.result.observation_results) == 1
    assert error.result.observation_results[0].eligible
    assert error.result.selected_observation is None
    assert error.result.selected_price is None


def test_eligible_chain_cannot_produce_quality_error():
    result = assess(make_chain())

    assert result.eligible

    with pytest.raises(
        ValueError,
        match="eligible chain",
    ):
        OpportunityMarketDataQualityError(result)


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        123,
        "invalid",
        [],
        {},
        object(),
    ],
)
def test_quality_error_rejects_invalid_result(value):
    with pytest.raises(
        TypeError,
        match="ChainQualityResult",
    ):
        OpportunityMarketDataQualityError(value)


def test_quality_error_can_be_raised_and_caught():
    result = assess(make_chain(delayed=True))

    with pytest.raises(
        OpportunityMarketDataQualityError,
        match="chain_delayed",
    ) as captured:
        raise OpportunityMarketDataQualityError(result)

    assert captured.value.result is result
