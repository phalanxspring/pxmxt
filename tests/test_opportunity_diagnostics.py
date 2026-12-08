"""Regression tests for opportunity quality diagnostics."""

from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone

import pytest

from app.data.contract_metadata import (
    OptionContractMetadata,
)
from app.data.market_data_quality import (
    MarketDataQualityConfig,
)
from app.data.options import (
    OptionChain,
    OptionContract,
    OptionQuote,
)
from app.services.opportunity_diagnostics import (
    ContractRejectionCount,
    OpportunityQualitySummary,
    summarize_opportunity_quality,
)
from app.services.opportunity_input import (
    prepare_opportunity_input,
)
from tests.support.market_quality import (
    standard_contract_metadata,
    valid_chain_metadata,
    valid_underlying_observations,
)


NOW = datetime(
    2026, 12, 7, 22, 40,
    tzinfo=timezone.utc,
)

CONFIG = MarketDataQualityConfig()

EXPIRATION = NOW.date() + timedelta(days=30)


def make_quote(
    symbol,
    *,
    age=5,
    multiplier=100,
    metadata=None,
):
    if metadata is None:
        metadata = standard_contract_metadata("SPY")

    return OptionQuote(
        contract=OptionContract(
            underlying_symbol="SPY",
            contract_symbol=symbol,
            option_type="put",
            strike=700.0,
            expiration=EXPIRATION,
            multiplier=multiplier,
            metadata=metadata,
        ),
        bid=1.0,
        ask=1.1,
        volume=500,
        open_interest=2000,
        implied_volatility=0.25,
        quote_timestamp=(
            NOW - timedelta(seconds=age)
        ),
        source="test",
    )


def make_chain(
    contracts,
    *,
    chain_age=1,
    underlying_age=2,
    reference_price=725.0,
    verified_price=721.96,
):
    return OptionChain(
        underlying_symbol="SPY",
        underlying_price=reference_price,
        as_of=(
            NOW - timedelta(seconds=chain_age)
        ),
        contracts=contracts,
        metadata=valid_chain_metadata(),
        underlying_observations=(
            valid_underlying_observations(
                "SPY",
                verified_price,
                NOW - timedelta(
                    seconds=underlying_age
                ),
            )
        ),
    )


def prepare(chain, config=CONFIG):
    return prepare_opportunity_input(
        chain,
        evaluated_at=NOW,
        config=config,
    )


def summarize(chain, config=CONFIG):
    return summarize_opportunity_quality(
        prepare(chain, config),
    )


def reason_counts(summary):
    return {
        item.reason: item.count
        for item in summary.contract_rejection_counts
    }


@pytest.fixture
def mixed_chain():
    return make_chain([
        make_quote("VALID_1"),
        make_quote("VALID_2"),
        make_quote("STALE_1", age=60),
        make_quote("STALE_2", age=90),
        make_quote("FUTURE", age=-1),
        make_quote("MINI", multiplier=10),
        make_quote(
            "UNKNOWN",
            age=60,
            metadata=OptionContractMetadata(),
        ),
    ])


@pytest.fixture
def prepared_input(mixed_chain):
    return prepare(mixed_chain)


# ============================================================
# Contract counts
# ============================================================


def test_summary_type(mixed_chain):
    result = summarize(mixed_chain)

    assert isinstance(
        result, OpportunityQualitySummary
    )


def test_mixed_contract_counts(mixed_chain):
    result = summarize(mixed_chain)

    assert result.original_contract_count == 7
    assert result.eligible_contract_count == 2
    assert result.rejected_contract_count == 5


def test_contract_count_conservation(mixed_chain):
    result = summarize(mixed_chain)

    assert (
        result.eligible_contract_count
        + result.rejected_contract_count
        == result.original_contract_count
    )


def test_empty_chain():
    result = summarize(make_chain([]))

    assert result.original_contract_count == 0
    assert result.eligible_contract_count == 0
    assert result.rejected_contract_count == 0
    assert result.contract_rejection_counts == ()


@pytest.mark.parametrize("count", [1, 2, 10])
def test_all_contracts_eligible(count):
    chain = make_chain([
        make_quote(f"VALID_{index}")
        for index in range(count)
    ])

    result = summarize(chain)

    assert result.original_contract_count == count
    assert result.eligible_contract_count == count
    assert result.rejected_contract_count == 0
    assert result.contract_rejection_counts == ()


@pytest.mark.parametrize("count", [1, 2, 10])
def test_all_contracts_rejected(count):
    chain = make_chain([
        make_quote(
            f"STALE_{index}",
            age=60,
        )
        for index in range(count)
    ])

    result = summarize(chain)

    assert result.original_contract_count == count
    assert result.eligible_contract_count == 0
    assert result.rejected_contract_count == count

    assert reason_counts(result) == {
        "option_quote_stale": count,
    }


# ============================================================
# Rejection diagnostics
# ============================================================


def test_exact_rejection_counts(mixed_chain):
    result = summarize(mixed_chain)

    assert reason_counts(result) == {
        "option_quote_stale": 3,
        "deliverables_unknown": 1,
        "exercise_style_unknown": 1,
        "mini_unknown": 1,
        "non_standard_unknown": 1,
        "option_quote_future": 1,
        "option_root_unknown": 1,
        "settlement_type_unknown": 1,
        "unsupported_multiplier": 1,
    }


def test_multiple_reasons_per_contract(mixed_chain):
    result = summarize(mixed_chain)

    total = sum(
        item.count
        for item in result.contract_rejection_counts
    )

    assert total == 11
    assert total > result.rejected_contract_count


def test_rejection_count_types(mixed_chain):
    result = summarize(mixed_chain)

    assert all(
        isinstance(item, ContractRejectionCount)
        for item in result.contract_rejection_counts
    )


def test_rejection_counts_are_positive(mixed_chain):
    result = summarize(mixed_chain)

    assert all(
        item.count > 0
        for item in result.contract_rejection_counts
    )


def test_no_reason_exceeds_rejected_count(mixed_chain):
    result = summarize(mixed_chain)

    assert all(
        item.count <= result.rejected_contract_count
        for item in result.contract_rejection_counts
    )


def test_rejection_reasons_unique(mixed_chain):
    result = summarize(mixed_chain)

    reasons = [
        item.reason
        for item in result.contract_rejection_counts
    ]

    assert len(reasons) == len(set(reasons))


def test_deterministic_reason_order(mixed_chain):
    result = summarize(mixed_chain)

    values = [
        (item.reason, item.count)
        for item in result.contract_rejection_counts
    ]

    assert values == sorted(
        values,
        key=lambda item: (-item[1], item[0]),
    )


def test_duplicate_reason_counted_once(prepared_input):
    assessments = list(
        prepared_input.contract_assessments
    )

    for index, assessment in enumerate(assessments):
        reasons = assessment.quote_quality.reasons

        if reasons:
            assessments[index] = replace(
                assessment,
                quote_quality=replace(
                    assessment.quote_quality,
                    reasons=reasons + reasons,
                ),
            )
            break

    modified = replace(
        prepared_input,
        contract_assessments=tuple(assessments),
    )

    original = summarize_opportunity_quality(
        prepared_input,
    )

    result = summarize_opportunity_quality(
        modified,
    )

    assert result == original


def test_contract_order_does_not_change_summary(
    mixed_chain,
):
    reversed_chain = mixed_chain.model_copy(
        update={
            "contracts": list(
                reversed(mixed_chain.contracts)
            )
        }
    )

    assert summarize(reversed_chain) == summarize(
        mixed_chain
    )


# ============================================================
# Underlying price provenance
# ============================================================


def test_verified_price_preserved(mixed_chain):
    result = summarize(mixed_chain)

    assert result.underlying_observation.price == 721.96


def test_underlying_symbol_preserved(mixed_chain):
    result = summarize(mixed_chain)

    assert result.underlying_observation.symbol == "SPY"


def test_underlying_source_preserved(mixed_chain):
    result = summarize(mixed_chain)

    assert result.underlying_observation.source == "test"


def test_underlying_basis_preserved(mixed_chain):
    result = summarize(mixed_chain)

    assert (
        result.underlying_observation.basis.value
        == "last_trade"
    )


def test_underlying_timestamp_preserved(mixed_chain):
    result = summarize(mixed_chain)

    assert (
        result.underlying_observation.observed_at
        == NOW - timedelta(seconds=2)
    )


def test_underlying_delay_status_preserved(mixed_chain):
    result = summarize(mixed_chain)

    assert (
        result.underlying_observation.is_delayed
        is False
    )


@pytest.mark.parametrize(
    "reference_price",
    [500.0, 600.0, 800.0, 1000.0],
)
def test_unverified_price_does_not_change_summary(
    reference_price,
):
    baseline = summarize(make_chain([]))

    result = summarize(
        make_chain(
            [],
            reference_price=reference_price,
        )
    )

    assert result == baseline


# ============================================================
# Freshness diagnostics
# ============================================================


@pytest.mark.parametrize(
    "chain_age,underlying_age",
    [
        (0, 0),
        (1, 2),
        (5, 10),
        (15.5, 20.25),
        (30, 30),
    ],
)
def test_snapshot_ages(chain_age, underlying_age):
    result = summarize(
        make_chain(
            [],
            chain_age=chain_age,
            underlying_age=underlying_age,
        )
    )

    assert result.chain_age_seconds == chain_age
    assert result.underlying_age_seconds == underlying_age


def test_default_quality_limits(mixed_chain):
    result = summarize(mixed_chain)

    assert result.max_chain_age_seconds == 30.0
    assert result.max_underlying_age_seconds == 30.0
    assert result.effective_max_quote_age_seconds == 30.0


@pytest.mark.parametrize(
    "limit,expected_eligible",
    [
        (0, 1),
        (1, 2),
        (5, 3),
        (30, 4),
    ],
)
def test_effective_quote_age_limit(
    limit,
    expected_eligible,
):
    config = MarketDataQualityConfig(
        max_option_quote_age_seconds=limit,
    )

    chain = make_chain([
        make_quote("AGE_0", age=0),
        make_quote("AGE_1", age=1),
        make_quote("AGE_5", age=5),
        make_quote("AGE_30", age=30),
    ])

    result = summarize(chain, config)

    assert (
        result.effective_max_quote_age_seconds
        == limit
    )

    assert (
        result.eligible_contract_count
        == expected_eligible
    )

    assert (
        result.rejected_contract_count
        == 4 - expected_eligible
    )


def test_custom_chain_and_underlying_limits():
    config = MarketDataQualityConfig(
        max_chain_age_seconds=5,
        max_underlying_age_seconds=10,
        max_option_quote_age_seconds=15,
    )

    result = summarize(
        make_chain(
            [],
            chain_age=5,
            underlying_age=10,
        ),
        config,
    )

    assert result.max_chain_age_seconds == 5
    assert result.max_underlying_age_seconds == 10
    assert result.effective_max_quote_age_seconds == 15


# ============================================================
# Immutability and repeatability
# ============================================================


def test_original_chain_not_modified(mixed_chain):
    original = mixed_chain.model_dump()

    summarize(mixed_chain)

    assert mixed_chain.model_dump() == original


def test_prepared_chain_not_modified(prepared_input):
    original = prepared_input.chain.model_dump()

    summarize_opportunity_quality(
        prepared_input,
    )

    assert prepared_input.chain.model_dump() == original


def test_summary_repeatable(mixed_chain):
    assert summarize(mixed_chain) == summarize(
        mixed_chain
    )


def test_summary_is_frozen(mixed_chain):
    result = summarize(mixed_chain)

    with pytest.raises(FrozenInstanceError):
        result.original_contract_count = 999


def test_rejection_count_is_frozen(mixed_chain):
    result = summarize(mixed_chain)

    with pytest.raises(FrozenInstanceError):
        result.contract_rejection_counts[0].count = 999


# ============================================================
# Defensive input validation
# ============================================================


@pytest.mark.parametrize(
    "invalid",
    [None, {}, [], "invalid", 123],
)
def test_invalid_prepared_input_rejected(invalid):
    with pytest.raises(TypeError):
        summarize_opportunity_quality(
            invalid,
        )


@pytest.mark.parametrize(
    "invalid",
    [None, {}, [], "invalid", 123],
)
def test_invalid_config_rejected(
    prepared_input,
    invalid,
):
    with pytest.raises(TypeError):
        summarize_opportunity_quality(
            replace(
                prepared_input,
                quality_config=invalid,
            )
        )


@pytest.mark.parametrize(
    "invalid_count",
    [-1, 0, 1, 6, 8, 100],
)
def test_inconsistent_original_count_rejected(
    prepared_input,
    invalid_count,
):
    modified = replace(
        prepared_input,
        original_contract_count=invalid_count,
    )

    with pytest.raises(
        ValueError,
        match="Inconsistent prepared contract counts",
    ):
        summarize_opportunity_quality(
            modified,
        )


def test_missing_assessment_rejected(prepared_input):
    modified = replace(
        prepared_input,
        contract_assessments=(
            prepared_input.contract_assessments[:-1]
        ),
    )

    with pytest.raises(
        ValueError,
        match="Inconsistent prepared contract counts",
    ):
        summarize_opportunity_quality(
            modified,
        )


def test_inconsistent_analytical_contracts_rejected(
    prepared_input,
):
    modified = replace(
        prepared_input,
        chain=prepared_input.chain.model_copy(
            update={"contracts": []},
        ),
    )

    with pytest.raises(
        ValueError,
        match="Inconsistent prepared contract counts",
    ):
        summarize_opportunity_quality(
            modified,
        )


def test_inconsistent_analytical_price_rejected(
    prepared_input,
):
    modified = replace(
        prepared_input,
        chain=prepared_input.chain.model_copy(
            update={"underlying_price": 999.0},
        ),
    )

    with pytest.raises(
        ValueError,
        match="analytical underlying price",
    ):
        summarize_opportunity_quality(
            modified,
        )


def test_missing_selected_observation_rejected(
    prepared_input,
):
    modified = replace(
        prepared_input,
        chain_quality=replace(
            prepared_input.chain_quality,
            selected_observation=None,
        ),
    )

    with pytest.raises(ValueError):
        summarize_opportunity_quality(
            modified,
        )


@pytest.mark.parametrize(
    "config,error_message",
    [
        (
            MarketDataQualityConfig(
                max_chain_age_seconds=0,
            ),
            "Chain age exceeds",
        ),
        (
            MarketDataQualityConfig(
                max_underlying_age_seconds=1,
            ),
            "Underlying observation age exceeds",
        ),
        (
            MarketDataQualityConfig(
                max_option_quote_age_seconds=4,
            ),
            "Eligible quote age exceeds",
        ),
    ],
)
def test_inconsistent_stricter_policy_rejected(
    prepared_input,
    config,
    error_message,
):
    with pytest.raises(
        ValueError,
        match=error_message,
    ):
        summarize_opportunity_quality(
            replace(
                prepared_input,
                quality_config=config,
            )
        )


@pytest.mark.parametrize(
    "age",
    [-1, 31, float("nan"), float("inf")],
)
def test_invalid_chain_age_rejected(
    prepared_input,
    age,
):
    modified = replace(
        prepared_input,
        chain_quality=replace(
            prepared_input.chain_quality,
            chain_age_seconds=age,
        ),
    )

    with pytest.raises(
        ValueError,
        match="Chain age exceeds",
    ):
        summarize_opportunity_quality(
            modified,
        )


@pytest.mark.parametrize(
    "age",
    [-1, 31, float("nan"), float("inf")],
)
def test_invalid_eligible_quote_age_rejected(
    prepared_input,
    age,
):
    assessments = list(
        prepared_input.contract_assessments
    )

    for index, assessment in enumerate(assessments):
        if assessment.eligible:
            assessments[index] = replace(
                assessment,
                quote_quality=replace(
                    assessment.quote_quality,
                    age_seconds=age,
                ),
            )
            break

    modified = replace(
        prepared_input,
        contract_assessments=tuple(assessments),
    )

    with pytest.raises(
        ValueError,
        match="Eligible quote age exceeds",
    ):
        summarize_opportunity_quality(
            modified,
        )
