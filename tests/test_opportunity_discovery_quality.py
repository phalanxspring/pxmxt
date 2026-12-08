"""Integration tests for mandatory discovery quality enforcement."""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest

from app.analytics.ranking import RankingConfig
from app.data.contract_metadata import OptionContractMetadata
from app.data.market_data_quality import (
    MarketDataRejectionReason as Reason,
)
from app.data.options import (
    OptionChain,
    OptionContract,
    OptionQuote,
)
from app.data.providers.base import MarketDataProvider
from app.data.services.market_data import MarketDataService
from app.services.opportunity_discovery import (
    OpportunityDiscoveryConfig,
    OpportunityDiscoveryService,
)
from app.services.opportunity_limits import (
    OpportunityResourceLimitError,
    OpportunityResourceLimits,
)
from app.services.opportunity_quality import (
    OpportunityMarketDataQualityError,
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

EXPIRATION = NOW.date() + timedelta(days=30)

SCANNER_PATH = (
    "app.services.opportunity_discovery.scan_opportunities"
)

PREPARATION_PATH = (
    "app.services.opportunity_discovery.prepare_opportunity_input"
)


def make_quote(
    symbol,
    strike,
    bid,
    ask,
    *,
    age=0,
    metadata=None,
    multiplier=100,
):
    if metadata is None:
        metadata = standard_contract_metadata("TEST")

    return OptionQuote(
        contract=OptionContract(
            underlying_symbol="TEST",
            contract_symbol=symbol,
            option_type="put",
            strike=strike,
            expiration=EXPIRATION,
            multiplier=multiplier,
            metadata=metadata,
        ),
        bid=bid,
        ask=ask,
        bid_size=20,
        ask_size=20,
        volume=500,
        open_interest=2000,
        implied_volatility=0.25,
        underlying_price=100.0,
        quote_timestamp=(
            NOW - timedelta(seconds=age)
        ),
        source="test",
    )


def make_chain(
    *,
    contracts=None,
    reference_price=100.0,
    verified_price=100.0,
    chain_age=0,
    underlying_age=0,
):
    if contracts is None:
        contracts = [
            make_quote("P90", 90, 1.0, 1.1),
            make_quote("P95", 95, 1.5, 1.6),
            make_quote("P100", 100, 2.5, 2.6),
        ]

    return OptionChain(
        underlying_symbol="TEST",
        underlying_price=reference_price,
        as_of=NOW - timedelta(seconds=chain_age),
        contracts=contracts,
        metadata=valid_chain_metadata(),
        underlying_observations=(
            valid_underlying_observations(
                "TEST",
                verified_price,
                NOW - timedelta(seconds=underlying_age),
            )
        ),
    )


def make_service(chain, *, limits=None):
    provider = Mock(spec=MarketDataProvider)
    provider.get_option_chain.return_value = chain

    market_data = MarketDataService(provider)

    if limits is None:
        service = OpportunityDiscoveryService(
            market_data,
        )
    else:
        service = OpportunityDiscoveryService(
            market_data,
            limits=limits,
        )

    return service, provider


def make_config(**overrides):
    values = {
        "strategies": ("bull_put",),
        "ranking": RankingConfig(
            research_mode=True,
            minimum_probability_of_profit=0.0,
            maximum_loss=10000.0,
        ),
        "max_quote_age_seconds": 30,
    }

    values.update(overrides)

    return OpportunityDiscoveryConfig(**values)


def discover(chain, *, limits=None, **overrides):
    service, _ = make_service(
        chain,
        limits=limits,
    )

    return service.discover(
        "TEST",
        config=make_config(**overrides),
        now=NOW,
    )


# ============================================================
# Valid discovery
# ============================================================


def test_valid_chain_produces_ranked_opportunities():
    result = discover(make_chain())

    assert result.symbol == "TEST"
    assert result.contract_count == 3
    assert result.candidate_count > 0
    assert result.eligible_count > 0
    assert result.returned_count > 0


def test_provider_snapshot_remains_unchanged():
    chain = make_chain(
        reference_price=110.0,
        verified_price=100.0,
    )

    original = chain.model_dump()

    result = discover(chain)

    assert chain.model_dump() == original
    assert chain.underlying_price == 110.0
    assert result.underlying_price == 100.0


@pytest.mark.parametrize(
    "reference_price",
    [50.0, 75.0, 125.0, 200.0],
)
def test_unverified_reference_price_cannot_change_results(
    reference_price,
):
    baseline = discover(
        make_chain(
            reference_price=100.0,
            verified_price=100.0,
        )
    )

    result = discover(
        make_chain(
            reference_price=reference_price,
            verified_price=100.0,
        )
    )

    assert result == baseline


def test_verified_price_changes_quantitative_results():
    baseline = discover(
        make_chain(verified_price=100.0)
    )

    changed = discover(
        make_chain(verified_price=105.0)
    )

    assert baseline.underlying_price == 100.0
    assert changed.underlying_price == 105.0

    baseline_probabilities = {
        (
            item.opportunity.long_quote.contract.contract_symbol,
            item.opportunity.short_quote.contract.contract_symbol,
        ): item.opportunity.probability_of_profit
        for item in baseline.opportunities
    }

    changed_probabilities = {
        (
            item.opportunity.long_quote.contract.contract_symbol,
            item.opportunity.short_quote.contract.contract_symbol,
        ): item.opportunity.probability_of_profit
        for item in changed.opportunities
    }

    assert baseline_probabilities
    assert changed_probabilities
    assert baseline_probabilities != changed_probabilities


# ============================================================
# Mandatory chain quality
# ============================================================


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("is_delayed", True, Reason.CHAIN_DELAYED),
        ("is_delayed", None, Reason.CHAIN_DELAY_UNKNOWN),
        ("is_truncated", True, Reason.CHAIN_TRUNCATED),
        (
            "is_truncated",
            None,
            Reason.CHAIN_TRUNCATION_UNKNOWN,
        ),
        (
            "underlying_is_delayed",
            True,
            Reason.UNDERLYING_DELAYED,
        ),
        (
            "underlying_is_delayed",
            None,
            Reason.UNDERLYING_DELAY_UNKNOWN,
        ),
    ],
)
def test_invalid_chain_never_reaches_scanner(
    field,
    value,
    reason,
):
    chain = make_chain()

    chain = chain.model_copy(
        update={
            "metadata": chain.metadata.model_copy(
                update={field: value},
            )
        }
    )

    with patch(SCANNER_PATH) as scanner:
        with pytest.raises(
            OpportunityMarketDataQualityError
        ) as captured:
            discover(chain)

        scanner.assert_not_called()

    assert reason in captured.value.result.reasons


@pytest.mark.parametrize(
    "age,reason",
    [
        (30.001, Reason.CHAIN_STALE),
        (60, Reason.CHAIN_STALE),
        (-1, Reason.CHAIN_TIMESTAMP_FUTURE),
    ],
)
def test_invalid_chain_timestamp_rejected(age, reason):
    chain = make_chain(chain_age=age)

    with patch(SCANNER_PATH) as scanner:
        with pytest.raises(
            OpportunityMarketDataQualityError
        ) as captured:
            discover(chain)

        scanner.assert_not_called()

    assert reason in captured.value.result.reasons


@pytest.mark.parametrize(
    "age",
    [30.001, 60, 300, -1],
)
def test_invalid_underlying_timestamp_rejected(age):
    chain = make_chain(underlying_age=age)

    with patch(SCANNER_PATH) as scanner:
        with pytest.raises(
            OpportunityMarketDataQualityError
        ) as captured:
            discover(
                chain,
                max_quote_age_seconds=300,
            )

        scanner.assert_not_called()

    assert (
        Reason.NO_ELIGIBLE_UNDERLYING_OBSERVATION
        in captured.value.result.reasons
    )


def test_missing_underlying_observation_rejected():
    chain = make_chain().model_copy(
        update={"underlying_observations": ()}
    )

    with patch(SCANNER_PATH) as scanner:
        with pytest.raises(
            OpportunityMarketDataQualityError
        ) as captured:
            discover(chain)

        scanner.assert_not_called()

    assert (
        Reason.UNDERLYING_OBSERVATIONS_MISSING
        in captured.value.result.reasons
    )


# ============================================================
# Contract eligibility
# ============================================================


def test_incompatible_contracts_cannot_form_spreads():
    chain = make_chain(
        contracts=[
            make_quote("P90", 90, 1.0, 1.1),
            make_quote("P95", 95, 1.5, 1.6),
            make_quote(
                "UNKNOWN",
                100,
                2.5,
                2.6,
                metadata=OptionContractMetadata(),
            ),
            make_quote(
                "MINI",
                105,
                5.0,
                5.1,
                multiplier=10,
            ),
        ],
    )

    result = discover(chain)

    assert result.contract_count == 4
    assert result.candidate_count == 1
    assert result.returned_count == 1

    opportunity = result.opportunities[0].opportunity

    assert (
        opportunity.long_quote.contract.contract_symbol
        == "P90"
    )

    assert (
        opportunity.short_quote.contract.contract_symbol
        == "P95"
    )


def test_all_incompatible_contracts_return_empty_result():
    chain = make_chain(
        contracts=[
            make_quote(
                "UNKNOWN",
                90,
                1.0,
                1.1,
                metadata=OptionContractMetadata(),
            ),
            make_quote(
                "MINI",
                95,
                1.5,
                1.6,
                multiplier=10,
            ),
        ],
    )

    result = discover(chain)

    assert result.contract_count == 2
    assert result.candidate_count == 0
    assert result.eligible_count == 0
    assert result.returned_count == 0
    assert result.opportunities == ()


def test_valid_empty_chain_returns_empty_result():
    result = discover(
        make_chain(contracts=[])
    )

    assert result.contract_count == 0
    assert result.candidate_count == 0
    assert result.eligible_count == 0
    assert result.returned_count == 0
    assert result.opportunities == ()


# ============================================================
# Mandatory quote freshness ceiling
# ============================================================


@pytest.mark.parametrize(
    "age,requested_limit,expected_candidates",
    [
        (0, 30, 1),
        (30, 30, 1),
        (30.001, 30, 0),
        (30.001, 300, 0),
        (60, 300, 0),
        (300, 300, 0),
        (-1, 300, 0),
        (5, 5, 1),
        (5.001, 5, 0),
        (0, 0, 1),
        (0.001, 0, 0),
    ],
)
def test_quote_freshness_policy(
    age,
    requested_limit,
    expected_candidates,
):
    chain = make_chain(
        contracts=[
            make_quote("P90", 90, 1.0, 1.1),
            make_quote(
                "P95",
                95,
                1.5,
                1.6,
                age=age,
            ),
        ],
    )

    result = discover(
        chain,
        max_quote_age_seconds=requested_limit,
    )

    assert result.contract_count == 2
    assert result.candidate_count == expected_candidates


# ============================================================
# Resource protection
# ============================================================


def test_raw_contract_limit_precedes_quality_filtering():
    chain = make_chain(
        contracts=[
            make_quote(
                f"P{index}",
                90 + index,
                1.0,
                1.1,
                metadata=OptionContractMetadata(),
            )
            for index in range(3)
        ],
    )

    limits = OpportunityResourceLimits(
        max_contracts=2,
    )

    with patch(PREPARATION_PATH) as preparation:
        with pytest.raises(
            OpportunityResourceLimitError
        ):
            discover(
                chain,
                limits=limits,
            )

        preparation.assert_not_called()


def test_pair_budget_applies_after_quality_filtering():
    chain = make_chain(
        contracts=[
            make_quote("P90", 90, 1.0, 1.1),
            make_quote("P95", 95, 1.5, 1.6),
            make_quote(
                "STALE",
                100,
                2.5,
                2.6,
                age=60,
            ),
        ],
    )

    result = discover(
        chain,
        limits=OpportunityResourceLimits(
            max_contracts=10,
            max_pair_evaluations=1,
        ),
    )

    assert result.contract_count == 3
    assert result.candidate_count == 1


def test_valid_contracts_still_subject_to_pair_budget():
    with pytest.raises(
        OpportunityResourceLimitError
    ):
        discover(
            make_chain(),
            limits=OpportunityResourceLimits(
                max_contracts=10,
                max_pair_evaluations=1,
            ),
        )

# ============================================================
# Discovery diagnostics integration
# ============================================================


def test_discovery_includes_quality_summary():
    from app.services.opportunity_diagnostics import (
        OpportunityQualitySummary,
    )

    result = discover(make_chain())

    assert isinstance(
        result.quality,
        OpportunityQualitySummary,
    )


def test_discovery_quality_counts_all_eligible():
    result = discover(make_chain())

    assert result.contract_count == 3
    assert result.quality.original_contract_count == 3
    assert result.quality.eligible_contract_count == 3
    assert result.quality.rejected_contract_count == 0


def test_discovery_quality_counts_mixed_contracts():
    chain = make_chain(
        contracts=[
            make_quote("P90", 90, 1.0, 1.1),
            make_quote("P95", 95, 1.5, 1.6),
            make_quote(
                "STALE",
                100,
                2.5,
                2.6,
                age=60,
            ),
            make_quote(
                "UNKNOWN",
                105,
                5.0,
                5.1,
                metadata=OptionContractMetadata(),
            ),
        ],
    )

    result = discover(chain)

    assert result.contract_count == 4
    assert result.quality.original_contract_count == 4
    assert result.quality.eligible_contract_count == 2
    assert result.quality.rejected_contract_count == 2

    assert result.candidate_count == 1
    assert result.returned_count == 1


def test_discovery_quality_distinguishes_empty_chain():
    result = discover(
        make_chain(contracts=[])
    )

    assert result.quality.original_contract_count == 0
    assert result.quality.eligible_contract_count == 0
    assert result.quality.rejected_contract_count == 0
    assert result.returned_count == 0


def test_discovery_quality_distinguishes_rejected_chain():
    result = discover(
        make_chain(
            contracts=[
                make_quote(
                    "STALE",
                    90,
                    1.0,
                    1.1,
                    age=60,
                ),
                make_quote(
                    "UNKNOWN",
                    95,
                    1.5,
                    1.6,
                    metadata=OptionContractMetadata(),
                ),
            ],
        )
    )

    assert result.quality.original_contract_count == 2
    assert result.quality.eligible_contract_count == 0
    assert result.quality.rejected_contract_count == 2
    assert result.returned_count == 0


def test_discovery_quality_distinguishes_no_spread_pairs():
    result = discover(
        make_chain(
            contracts=[
                make_quote("P90", 90, 1.0, 1.1),
            ],
        )
    )

    assert result.quality.original_contract_count == 1
    assert result.quality.eligible_contract_count == 1
    assert result.quality.rejected_contract_count == 0

    assert result.candidate_count == 0
    assert result.returned_count == 0


def test_discovery_quality_uses_verified_price():
    result = discover(
        make_chain(
            reference_price=125.0,
            verified_price=101.25,
        )
    )

    observation = result.quality.underlying_observation

    assert result.underlying_price == 101.25
    assert observation.price == 101.25
    assert observation.symbol == result.symbol
    assert observation.observed_at == NOW
    assert observation.source == "test"
    assert observation.is_delayed is False


@pytest.mark.parametrize(
    "chain_age,underlying_age",
    [
        (0, 0),
        (1, 2),
        (5, 10),
        (15, 20),
        (30, 30),
    ],
)
def test_discovery_quality_preserves_snapshot_ages(
    chain_age,
    underlying_age,
):
    result = discover(
        make_chain(
            chain_age=chain_age,
            underlying_age=underlying_age,
        )
    )

    assert result.quality.chain_age_seconds == chain_age

    assert (
        result.quality.underlying_age_seconds
        == underlying_age
    )


@pytest.mark.parametrize(
    "requested_limit,effective_limit",
    [
        (0, 0),
        (1, 1),
        (5, 5),
        (15, 15),
        (30, 30),
        (60, 30),
        (300, 30),
    ],
)
def test_discovery_quality_reports_effective_policy(
    requested_limit,
    effective_limit,
):
    result = discover(
        make_chain(),
        max_quote_age_seconds=requested_limit,
    )

    assert (
        result.quality.effective_max_quote_age_seconds
        == effective_limit
    )

    assert result.quality.max_chain_age_seconds == 30
    assert result.quality.max_underlying_age_seconds == 30


@pytest.mark.parametrize(
    "requested_limit",
    [0, 5, 15, 30, 300],
)
def test_discovery_quality_matches_preparation(
    requested_limit,
):
    from app.data.market_data_quality import (
        MarketDataQualityConfig,
    )
    from app.services.opportunity_input import (
        prepare_opportunity_input,
    )
    from app.services.opportunity_diagnostics import (
        summarize_opportunity_quality,
    )

    chain = make_chain(
        contracts=[
            make_quote("P90", 90, 1.0, 1.1),
            make_quote(
                "P95",
                95,
                1.5,
                1.6,
                age=5,
            ),
            make_quote(
                "P100",
                100,
                2.5,
                2.6,
                age=60,
            ),
        ],
        reference_price=120.0,
        verified_price=100.0,
    )

    expected = summarize_opportunity_quality(
        prepare_opportunity_input(
            chain,
            evaluated_at=NOW,
            config=MarketDataQualityConfig(
                max_option_quote_age_seconds=min(
                    requested_limit,
                    30,
                ),
            ),
        )
    )

    result = discover(
        chain,
        max_quote_age_seconds=requested_limit,
    )

    assert result.quality == expected


def test_discovery_quality_independent_of_result_limit():
    chain = make_chain()

    full = discover(chain, limit=25)
    limited = discover(chain, limit=1)

    assert full.quality == limited.quality

    assert (
        full.candidate_count
        == limited.candidate_count
    )

    assert (
        full.eligible_count
        == limited.eligible_count
    )

    assert full.returned_count > 1
    assert limited.returned_count == 1


def test_discovery_quality_does_not_modify_snapshot():
    chain = make_chain(
        reference_price=125.0,
        verified_price=100.0,
    )

    original = chain.model_dump()

    result = discover(chain)

    assert chain.model_dump() == original
    assert result.quality.underlying_observation.price == 100.0


def test_discovery_quality_is_repeatable():
    chain = make_chain()

    first = discover(chain)
    second = discover(chain)

    assert first.quality == second.quality
    assert first == second


def test_discovery_quality_generated_once():
    from app.services.opportunity_diagnostics import (
        summarize_opportunity_quality,
    )

    with patch(
        "app.services.opportunity_discovery."
        "summarize_opportunity_quality",
        wraps=summarize_opportunity_quality,
    ) as summarize:
        result = discover(make_chain())

        summarize.assert_called_once()

    prepared = summarize.call_args.args[0]

    assert (
        result.quality
        == summarize_opportunity_quality(prepared)
    )


def test_invalid_chain_does_not_generate_success_diagnostics():
    chain = make_chain(chain_age=60)

    with patch(
        "app.services.opportunity_discovery."
        "summarize_opportunity_quality"
    ) as summarize:
        with pytest.raises(
            OpportunityMarketDataQualityError
        ):
            discover(chain)

        summarize.assert_not_called()
