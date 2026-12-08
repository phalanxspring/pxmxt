"""Regression tests for validated opportunity discovery input."""

from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app.data.chain_metadata import OptionChainMetadata
from app.data.contract_metadata import (
    DeliverableAssetType,
    ExerciseStyle,
    OptionContractMetadata,
    OptionDeliverable,
    SettlementType,
)
from app.data.market_data_quality import (
    MarketDataQualityConfig,
    MarketDataRejectionReason as Reason,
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
from app.services.opportunity_input import (
    OpportunityContractAssessment,
    PreparedOpportunityInput,
    prepare_opportunity_input,
)
from app.services.opportunity_quality import (
    OpportunityMarketDataQualityError,
)


NOW = datetime(
    2026, 12, 7, 22, 40,
    tzinfo=timezone.utc,
)

EXPIRATION = NOW.date() + timedelta(days=30)


def standard_metadata(**overrides):
    values = {
        "non_standard": False,
        "mini": False,
        "exercise_style": ExerciseStyle.AMERICAN,
        "settlement_type": SettlementType.PHYSICAL,
        "option_root": "SPY",
        "deliverables": (
            OptionDeliverable(
                symbol="SPY",
                asset_type=DeliverableAssetType.EQUITY,
                units=100,
            ),
        ),
    }

    values.update(overrides)

    return OptionContractMetadata(**values)


def make_quote(
    symbol="SPY_TEST_PUT",
    *,
    strike=700,
    age=5,
    metadata=None,
    multiplier=100,
    volume=500,
    open_interest=2000,
    implied_volatility=0.25,
):
    if metadata is None:
        metadata = standard_metadata()

    return OptionQuote(
        contract=OptionContract(
            underlying_symbol="SPY",
            contract_symbol=symbol,
            option_type="put",
            strike=strike,
            expiration=EXPIRATION,
            multiplier=multiplier,
            metadata=metadata,
        ),
        bid=1.0,
        ask=1.1,
        volume=volume,
        open_interest=open_interest,
        implied_volatility=implied_volatility,
        quote_timestamp=(
            NOW - timedelta(seconds=age)
        ),
        source="test",
    )


def make_observation(
    *,
    price=721.96,
    age=5,
    delayed=False,
    basis=UnderlyingPriceBasis.LAST_TRADE,
):
    return UnderlyingPriceObservation(
        symbol="SPY",
        price=price,
        observed_at=NOW - timedelta(seconds=age),
        basis=basis,
        source="test",
        is_delayed=delayed,
    )


def make_chain(
    *,
    contracts=None,
    observations=None,
    reference_price=725.0,
    delayed=False,
    truncated=False,
    underlying_delayed=False,
    age=1,
):
    if contracts is None:
        contracts = [make_quote()]

    if observations is None:
        observations = (make_observation(),)

    return OptionChain(
        underlying_symbol="SPY",
        underlying_price=reference_price,
        as_of=NOW - timedelta(seconds=age),
        contracts=contracts,
        metadata=OptionChainMetadata(
            is_delayed=delayed,
            is_truncated=truncated,
            underlying_is_delayed=underlying_delayed,
        ),
        underlying_observations=observations,
    )


def prepare(chain, **overrides):
    arguments = {"evaluated_at": NOW}
    arguments.update(overrides)

    return prepare_opportunity_input(
        chain,
        **arguments,
    )


# ============================================================
# Successful preparation
# ============================================================


def test_valid_chain_preparation():
    chain = make_chain()

    result = prepare(chain)

    assert isinstance(
        result,
        PreparedOpportunityInput,
    )

    assert result.chain_quality.eligible
    assert result.original_contract_count == 1
    assert result.eligible_contract_count == 1
    assert result.rejected_contract_count == 0

    assert result.chain.contracts == chain.contracts
    assert result.chain.underlying_symbol == "SPY"


@pytest.mark.parametrize(
    "reference_price",
    [1.0, 100.0, 725.0, 9999.0],
)
def test_verified_price_replaces_reference_price(
    reference_price,
):
    chain = make_chain(
        reference_price=reference_price,
    )

    result = prepare(chain)

    assert result.chain.underlying_price == 721.96
    assert chain.underlying_price == reference_price

    assert (
        result.chain_quality.selected_price
        == result.chain.underlying_price
    )


def test_newest_eligible_observation_is_used():
    chain = make_chain(
        observations=(
            make_observation(price=710.0, age=20),
            make_observation(price=720.0, age=5),
            make_observation(price=730.0, age=60),
        ),
    )

    result = prepare(chain)

    assert result.chain.underlying_price == 720.0


def test_chain_metadata_is_preserved():
    chain = make_chain()

    result = prepare(chain)

    assert result.chain.metadata == chain.metadata
    assert result.chain.as_of == chain.as_of

    assert (
        result.chain.underlying_observations
        == chain.underlying_observations
    )


def test_original_snapshot_is_not_modified():
    chain = make_chain(
        contracts=[
            make_quote("VALID"),
            make_quote("STALE", age=60),
        ],
    )

    original = chain.model_dump()

    result = prepare(chain)

    assert chain.model_dump() == original
    assert result.chain is not chain
    assert result.chain.contracts is not chain.contracts

    assert len(chain.contracts) == 2
    assert len(result.chain.contracts) == 1


def test_eligible_quote_values_are_preserved():
    quote = make_quote()

    result = prepare(
        make_chain(contracts=[quote])
    )

    assert (
        result.chain.contracts[0].model_dump()
        == quote.model_dump()
    )


def test_preparation_is_repeatable():
    chain = make_chain()

    assert prepare(chain) == prepare(chain)


def test_result_is_frozen():
    result = prepare(make_chain())

    with pytest.raises(FrozenInstanceError):
        result.original_contract_count = 100


# ============================================================
# Chain-level rejection
# ============================================================


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("delayed", True, Reason.CHAIN_DELAYED),
        ("delayed", None, Reason.CHAIN_DELAY_UNKNOWN),
        ("truncated", True, Reason.CHAIN_TRUNCATED),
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
        ("age", 30.001, Reason.CHAIN_STALE),
        ("age", 60, Reason.CHAIN_STALE),
        ("age", -1, Reason.CHAIN_TIMESTAMP_FUTURE),
    ],
)
def test_invalid_chain_rejected(field, value, reason):
    chain = make_chain(**{field: value})

    with pytest.raises(
        OpportunityMarketDataQualityError
    ) as captured:
        prepare(chain)

    assert reason in captured.value.result.reasons
    assert not captured.value.result.eligible


@pytest.mark.parametrize(
    "observations",
    [
        (),
        (make_observation(age=60),),
        (make_observation(age=-1),),
        (make_observation(delayed=True),),
        (make_observation(delayed=None),),
        (
            make_observation(
                basis=UnderlyingPriceBasis.BID_ASK_MIDPOINT,
            ),
        ),
    ],
)
def test_no_eligible_underlying_price_rejected(
    observations,
):
    chain = make_chain(observations=observations)

    with pytest.raises(
        OpportunityMarketDataQualityError
    ) as captured:
        prepare(chain)

    assert (
        Reason.NO_ELIGIBLE_UNDERLYING_OBSERVATION
        in captured.value.result.reasons
    )

    assert captured.value.result.selected_price is None


def test_conflicting_latest_observations_rejected():
    chain = make_chain(
        observations=(
            make_observation(price=710.0),
            make_observation(price=720.0),
        ),
    )

    with pytest.raises(
        OpportunityMarketDataQualityError
    ) as captured:
        prepare(chain)

    assert (
        Reason.UNDERLYING_OBSERVATION_CONFLICT
        in captured.value.result.reasons
    )


def test_invalid_chain_stops_contract_processing():
    chain = make_chain(delayed=True)

    with (
        patch(
            "app.services.opportunity_input."
            "evaluate_contract_eligibility"
        ) as eligibility,
        patch(
            "app.services.opportunity_input."
            "evaluate_quote_quality"
        ) as quality,
    ):
        with pytest.raises(
            OpportunityMarketDataQualityError
        ):
            prepare(chain)

        eligibility.assert_not_called()
        quality.assert_not_called()


# ============================================================
# Contract compatibility
# ============================================================


@pytest.mark.parametrize(
    "metadata",
    [
        OptionContractMetadata(),
        standard_metadata(non_standard=True),
        standard_metadata(non_standard=None),
        standard_metadata(mini=True),
        standard_metadata(mini=None),
        standard_metadata(
            exercise_style=ExerciseStyle.EUROPEAN,
        ),
        standard_metadata(exercise_style=None),
        standard_metadata(
            settlement_type=SettlementType.CASH,
        ),
        standard_metadata(settlement_type=None),
        standard_metadata(option_root="QQQ"),
        standard_metadata(option_root=None),
        standard_metadata(deliverables=None),
        standard_metadata(deliverables=()),
        standard_metadata(
            deliverables=(
                OptionDeliverable(
                    symbol="QQQ",
                    asset_type=DeliverableAssetType.EQUITY,
                    units=100,
                ),
            ),
        ),
        standard_metadata(
            deliverables=(
                OptionDeliverable(
                    symbol="SPY",
                    asset_type=DeliverableAssetType.EQUITY,
                    units=50,
                ),
            ),
        ),
    ],
)
def test_incompatible_contract_excluded(metadata):
    chain = make_chain(
        contracts=[
            make_quote(metadata=metadata),
        ],
    )

    result = prepare(chain)

    assert result.chain_quality.eligible
    assert result.chain.contracts == []
    assert result.original_contract_count == 1
    assert result.eligible_contract_count == 0
    assert result.rejected_contract_count == 1

    assessment = result.contract_assessments[0]

    assert not assessment.eligible
    assert not assessment.contract_eligibility.eligible
    assert assessment.contract_eligibility.reasons
    assert assessment.quote_quality.eligible


@pytest.mark.parametrize(
    "multiplier",
    [1, 10, 50, 150, 1000],
)
def test_unsupported_multiplier_excluded(multiplier):
    chain = make_chain(
        contracts=[
            make_quote(multiplier=multiplier),
        ],
    )

    result = prepare(chain)

    assert result.chain.contracts == []
    assert result.rejected_contract_count == 1


# ============================================================
# Quote freshness
# ============================================================


@pytest.mark.parametrize(
    "age,eligible",
    [
        (0, True),
        (0.001, True),
        (5, True),
        (29.999, True),
        (30, True),
        (30.001, False),
        (60, False),
        (-0.001, False),
        (-1, False),
    ],
)
def test_quote_freshness_boundaries(age, eligible):
    result = prepare(
        make_chain(
            contracts=[make_quote(age=age)],
        )
    )

    assessment = result.contract_assessments[0]

    assert assessment.eligible is eligible
    assert assessment.quote_quality.eligible is eligible
    assert assessment.contract_eligibility.eligible

    assert result.eligible_contract_count == int(eligible)

    assert (
        result.rejected_contract_count
        == int(not eligible)
    )


@pytest.mark.parametrize(
    "age,reason",
    [
        (60, Reason.OPTION_QUOTE_STALE),
        (-1, Reason.OPTION_QUOTE_FUTURE),
    ],
)
def test_quote_rejection_reason_preserved(age, reason):
    result = prepare(
        make_chain(
            contracts=[make_quote(age=age)],
        )
    )

    assessment = result.contract_assessments[0]

    assert reason in assessment.quote_quality.reasons
    assert not assessment.eligible


def test_multiple_contract_failures_preserved():
    quote = make_quote(
        age=60,
        metadata=OptionContractMetadata(),
    )

    result = prepare(
        make_chain(contracts=[quote])
    )

    assessment = result.contract_assessments[0]

    assert not assessment.contract_eligibility.eligible
    assert not assessment.quote_quality.eligible
    assert not assessment.eligible

    assert assessment.contract_eligibility.reasons

    assert (
        Reason.OPTION_QUOTE_STALE
        in assessment.quote_quality.reasons
    )


# ============================================================
# Mixed and empty chains
# ============================================================


def test_mixed_chain_retains_only_eligible_quotes():
    chain = make_chain(
        contracts=[
            make_quote("VALID_1", strike=700),
            make_quote("STALE", strike=705, age=60),
            make_quote("VALID_2", strike=710),
            make_quote("FUTURE", strike=715, age=-1),
            make_quote(
                "UNKNOWN",
                strike=720,
                metadata=OptionContractMetadata(),
            ),
            make_quote(
                "MINI",
                strike=725,
                multiplier=10,
            ),
        ],
    )

    result = prepare(chain)

    assert result.original_contract_count == 6
    assert result.eligible_contract_count == 2
    assert result.rejected_contract_count == 4

    assert [
        quote.contract.contract_symbol
        for quote in result.chain.contracts
    ] == ["VALID_1", "VALID_2"]

    assert [
        assessment.contract_symbol
        for assessment in result.contract_assessments
    ] == [
        "VALID_1",
        "STALE",
        "VALID_2",
        "FUTURE",
        "UNKNOWN",
        "MINI",
    ]


def test_valid_empty_chain():
    result = prepare(
        make_chain(contracts=[])
    )

    assert result.chain_quality.eligible
    assert result.chain.contracts == []
    assert result.original_contract_count == 0
    assert result.eligible_contract_count == 0
    assert result.rejected_contract_count == 0
    assert result.contract_assessments == ()


def test_all_ineligible_contracts():
    result = prepare(
        make_chain(
            contracts=[
                make_quote("STALE", age=60),
                make_quote("MINI", multiplier=10),
            ],
        )
    )

    assert result.chain_quality.eligible
    assert result.chain.contracts == []
    assert result.original_contract_count == 2
    assert result.eligible_contract_count == 0
    assert result.rejected_contract_count == 2


def test_assessment_identity_and_immutability():
    result = prepare(make_chain())

    assessment = result.contract_assessments[0]

    assert isinstance(
        assessment,
        OpportunityContractAssessment,
    )

    assert assessment.contract_symbol == "SPY_TEST_PUT"

    with pytest.raises(FrozenInstanceError):
        assessment.quote_quality = None


# ============================================================
# Independent freshness configuration
# ============================================================


def test_custom_quote_freshness_limit():
    chain = make_chain(
        contracts=[
            make_quote("FRESH", age=10),
            make_quote("STALE", age=10.001),
        ],
    )

    result = prepare(
        chain,
        config=MarketDataQualityConfig(
            max_option_quote_age_seconds=10,
        ),
    )

    assert result.chain_quality.eligible
    assert result.eligible_contract_count == 1

    assert (
        result.chain.contracts[0]
        .contract.contract_symbol
        == "FRESH"
    )


def test_custom_chain_freshness_limit():
    chain = make_chain(age=6)

    with pytest.raises(
        OpportunityMarketDataQualityError
    ) as captured:
        prepare(
            chain,
            config=MarketDataQualityConfig(
                max_chain_age_seconds=5,
            ),
        )

    assert Reason.CHAIN_STALE in captured.value.result.reasons


def test_custom_underlying_freshness_limit():
    chain = make_chain(
        observations=(make_observation(age=11),),
    )

    with pytest.raises(
        OpportunityMarketDataQualityError
    ) as captured:
        prepare(
            chain,
            config=MarketDataQualityConfig(
                max_underlying_age_seconds=10,
            ),
        )

    assert (
        Reason.NO_ELIGIBLE_UNDERLYING_OBSERVATION
        in captured.value.result.reasons
    )


def test_zero_age_limits():
    chain = make_chain(
        age=0,
        observations=(make_observation(age=0),),
        contracts=[
            make_quote("FRESH", age=0),
            make_quote("STALE", age=0.001),
        ],
    )

    result = prepare(
        chain,
        config=MarketDataQualityConfig(
            max_chain_age_seconds=0,
            max_underlying_age_seconds=0,
            max_option_quote_age_seconds=0,
        ),
    )

    assert result.eligible_contract_count == 1
    assert result.rejected_contract_count == 1


# ============================================================
# Separation from quantitative scanner
# ============================================================


@pytest.mark.parametrize(
    "overrides",
    [
        {"volume": 0},
        {"volume": None},
        {"open_interest": 0},
        {"open_interest": None},
        {"implied_volatility": None},
    ],
)
def test_scanner_filters_remain_separate(overrides):
    quote = make_quote(**overrides)

    result = prepare(
        make_chain(contracts=[quote])
    )

    assert result.eligible_contract_count == 1
    assert result.chain.contracts == [quote]


# ============================================================
# Input validation
# ============================================================


@pytest.mark.parametrize(
    "invalid",
    [None, True, 123, {}, [], "invalid"],
)
def test_invalid_chain_input(invalid):
    with pytest.raises(TypeError):
        prepare(invalid)


@pytest.mark.parametrize(
    "invalid",
    [None, True, 123, {}, [], "invalid"],
)
def test_invalid_evaluation_time(invalid):
    with pytest.raises(TypeError):
        prepare(
            make_chain(),
            evaluated_at=invalid,
        )


def test_naive_evaluation_time():
    with pytest.raises(ValueError, match="timezone"):
        prepare(
            make_chain(),
            evaluated_at=NOW.replace(tzinfo=None),
        )


def test_non_utc_evaluation_time():
    local_time = NOW.astimezone(
        timezone(timedelta(hours=-10))
    )

    result = prepare(
        make_chain(),
        evaluated_at=local_time,
    )

    assert result.chain_quality.evaluated_at == NOW
    assert result.eligible_contract_count == 1


@pytest.mark.parametrize(
    "invalid",
    [None, True, 123, {}, [], "invalid"],
)
def test_invalid_configuration(invalid):
    with pytest.raises(TypeError):
        prepare(
            make_chain(),
            config=invalid,
        )
