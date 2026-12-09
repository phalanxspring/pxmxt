
"""Serialization tests for opportunity discovery API schemas."""

import json

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from tests.support.market_quality import (
    standard_contract_metadata,
    valid_chain_metadata,
    valid_underlying_observations,
)
from pydantic import ValidationError

from app.analytics.ranking import (
    RankingConfig,
    RankingProfile,
)
from app.data.options import (
    OptionChain,
    OptionContract,
    OptionQuote,
)
from app.data.providers.base import MarketDataProvider
from app.data.services.market_data import MarketDataService
from app.schemas.market_data import OptionQuoteResponse
from app.schemas.opportunities import (
    OpportunityDiscoveryResponse,
    RankedOpportunityResponse,
    SpreadAnalysisResponse,
    SpreadOpportunityResponse,
)
from app.services.opportunity_discovery import (
    OpportunityDiscoveryConfig,
    OpportunityDiscoveryService,
)


NOW = datetime(
    2026, 12, 7, 20, 0,
    tzinfo=timezone.utc,
)

EXPIRATION = NOW.date() + timedelta(days=30)


@pytest.fixture
def discovery_result():
    """Generate actual ranked opportunities from synthetic quotes."""

    contracts = [
        ("P90", "put", 90, 1.00, 1.10),
        ("P95", "put", 95, 1.50, 1.60),
        ("P100", "put", 100, 2.50, 2.60),
        ("C100", "call", 100, 2.50, 2.60),
        ("C105", "call", 105, 1.50, 1.60),
        ("C110", "call", 110, 1.00, 1.10),
    ]

    quotes = []

    for symbol, option_type, strike, bid, ask in contracts:
        quotes.append(
            OptionQuote(
                contract=OptionContract(
                    underlying_symbol="SPY",
                    contract_symbol=symbol,
                    option_type=option_type,
                    strike=strike,
                    expiration=EXPIRATION,
                    multiplier=100,
                    metadata=standard_contract_metadata("SPY"),
                ),
                bid=bid,
                ask=ask,
                bid_size=20,
                ask_size=20,
                volume=500,
                open_interest=2000,
                implied_volatility=0.25,
                underlying_price=100.0,
                quote_timestamp=NOW,
                source="test",
            )
        )

    chain = OptionChain(
        underlying_symbol="SPY",
        underlying_price=100.0,
        as_of=NOW,
        contracts=quotes,
        metadata=valid_chain_metadata(),
        underlying_observations=(
            valid_underlying_observations(
                "SPY",
                100.0,
                NOW,
            )
        ),
    )

    provider = Mock(spec=MarketDataProvider)
    provider.get_option_chain.return_value = chain

    service = OpportunityDiscoveryService(
        MarketDataService(provider)
    )

    config = OpportunityDiscoveryConfig(
        strategies=(
            "bull_put",
            "bear_call",
            "bull_call",
            "bear_put",
        ),
        ranking=RankingConfig(
            research_mode=True,
            minimum_probability_of_profit=0.0,
            maximum_loss=10000.0,
        ),
        commission_per_contract_per_leg=0.65,
    )

    result = service.discover(
        "SPY",
        config=config,
        now=NOW,
    )

    assert result.opportunities

    return result


def test_discovery_response_serializes_metadata(
    discovery_result,
):
    response = OpportunityDiscoveryResponse.model_validate(
        discovery_result
    )

    assert response.symbol == discovery_result.symbol

    assert response.underlying_price == (
        discovery_result.underlying_price
    )

    assert response.chain_as_of == (
        discovery_result.chain_as_of
    )

    assert response.evaluated_at == (
        discovery_result.evaluated_at
    )

    assert response.profile == discovery_result.profile

    assert response.contract_count == (
        discovery_result.contract_count
    )

    assert response.candidate_count == (
        discovery_result.candidate_count
    )

    assert response.eligible_count == (
        discovery_result.eligible_count
    )

    assert response.returned_count == (
        discovery_result.returned_count
    )

    assert len(response.opportunities) == (
        discovery_result.returned_count
    )


def test_discovery_response_preserves_ranking(
    discovery_result,
):
    response = OpportunityDiscoveryResponse.model_validate(
        discovery_result
    )

    for actual, expected in zip(
        response.opportunities,
        discovery_result.opportunities,
        strict=True,
    ):
        assert actual.profile == expected.profile
        assert actual.score == expected.score

        assert actual.probability_score == (
            expected.probability_score
        )

        assert actual.expected_value_score == (
            expected.expected_value_score
        )

        assert actual.return_on_risk_score == (
            expected.return_on_risk_score
        )

        assert actual.liquidity_score == (
            expected.liquidity_score
        )


def test_discovery_response_preserves_analytics(
    discovery_result,
):
    response = OpportunityDiscoveryResponse.model_validate(
        discovery_result
    )

    for actual, expected in zip(
        response.opportunities,
        discovery_result.opportunities,
        strict=True,
    ):
        actual = actual.opportunity
        expected = expected.opportunity

        assert actual.strategy == expected.strategy
        assert actual.expiration == expected.expiration

        for field in (
            "probability_of_profit",
            "probability_volatility",
            "expected_gross_pnl",
            "commission_cost",
            "expected_net_pnl",
            "expected_return_on_risk",
            "risk_reward_ratio",
            "greeks_per_share",
            "greeks_total",
        ):
            assert getattr(actual, field) == (
                getattr(expected, field)
            )

        for field in SpreadAnalysisResponse.model_fields:
            assert getattr(actual.analysis, field) == (
                getattr(expected.analysis, field)
            )


def test_discovery_response_serializes_option_legs(
    discovery_result,
):
    response = OpportunityDiscoveryResponse.model_validate(
        discovery_result
    )

    for actual, expected in zip(
        response.opportunities,
        discovery_result.opportunities,
        strict=True,
    ):
        for leg in ("long_quote", "short_quote"):
            actual_quote = getattr(
                actual.opportunity,
                leg,
            )

            expected_quote = getattr(
                expected.opportunity,
                leg,
            )

            assert actual_quote.model_dump() == (
                expected_quote.model_dump()
            )


def test_discovery_response_supports_all_strategies(
    discovery_result,
):
    response = OpportunityDiscoveryResponse.model_validate(
        discovery_result
    )

    strategies = {
        item.opportunity.strategy
        for item in response.opportunities
    }

    assert strategies == {
        "bull_put",
        "bear_call",
        "bull_call",
        "bear_put",
    }


def test_discovery_response_serializes_json(
    discovery_result,
):
    response = OpportunityDiscoveryResponse.model_validate(
        discovery_result
    )

    data = json.loads(response.model_dump_json())

    assert data["symbol"] == "SPY"

    assert data["chain_as_of"] == (
        "2026-12-07T20:00:00Z"
    )

    assert data["evaluated_at"] == (
        "2026-12-07T20:00:00Z"
    )

    assert data["profile"] == (
        "high_probability_income"
    )

    assert isinstance(data["opportunities"], list)

    assert len(data["opportunities"]) == (
        data["returned_count"]
    )

    opportunity = data["opportunities"][0]["opportunity"]

    assert opportunity["expiration"] == (
        EXPIRATION.isoformat()
    )

    assert isinstance(
        opportunity["greeks_per_share"],
        dict,
    )

    assert isinstance(
        opportunity["greeks_total"],
        dict,
    )

    assert opportunity["commission_cost"] > 0


def test_discovery_response_json_round_trip(
    discovery_result,
):
    response = OpportunityDiscoveryResponse.model_validate(
        discovery_result
    )

    restored = OpportunityDiscoveryResponse.model_validate_json(
        response.model_dump_json()
    )

    assert restored == response


def test_discovery_response_handles_empty_results(
    discovery_result,
):
    empty_result = replace(
        discovery_result,
        contract_count=0,
        candidate_count=0,
        eligible_count=0,
        ranking_diagnostics=replace(
            discovery_result.ranking_diagnostics,
            candidate_count=0,
            eligible_count=0,
            rejected_candidate_count=0,
            rejection_counts=(),
        ),
        opportunities=(),
        scan_diagnostics=replace(
            discovery_result.scan_diagnostics,
            filtered_contract_count=0,
            potential_pair_count=0,
            evaluated_pair_count=0,
            missing_implied_volatility_count=0,
            invalid_expiration_count=0,
            calculation_rejection_count=0,
            successful_opportunity_count=0,
        ),
        quality=replace(
            discovery_result.quality,
            original_contract_count=0,
            eligible_contract_count=0,
            rejected_contract_count=0,
            contract_rejection_counts=(),
        ),
    )

    response = OpportunityDiscoveryResponse.model_validate(
        empty_result
    )

    data = response.model_dump(mode="json")

    assert data["contract_count"] == 0
    assert data["candidate_count"] == 0
    assert data["eligible_count"] == 0
    assert data["returned_count"] == 0
    assert data["opportunities"] == []


@pytest.mark.parametrize(
    "value",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
    ],
)
def test_discovery_response_rejects_nonfinite_analytics(
    discovery_result,
    value,
):
    ranked = discovery_result.opportunities[0]

    invalid_opportunity = replace(
        ranked.opportunity,
        expected_net_pnl=value,
    )

    invalid_ranked = replace(
        ranked,
        opportunity=invalid_opportunity,
    )

    invalid_result = replace(
        discovery_result,
        opportunities=(invalid_ranked,),
    )

    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(
            invalid_result
        )


@pytest.mark.parametrize(
    "value",
    [-0.01, 1.01],
)
def test_opportunity_response_rejects_invalid_probability(
    discovery_result,
    value,
):
    opportunity = (
        discovery_result.opportunities[0].opportunity
    )

    invalid = replace(
        opportunity,
        probability_of_profit=value,
    )

    with pytest.raises(ValidationError):
        SpreadOpportunityResponse.model_validate(
            invalid
        )


@pytest.mark.parametrize(
    "value",
    [-1.0, 101.0],
)
def test_ranked_response_rejects_invalid_score(
    discovery_result,
    value,
):
    invalid = replace(
        discovery_result.opportunities[0],
        score=value,
    )

    with pytest.raises(ValidationError):
        RankedOpportunityResponse.model_validate(
            invalid
        )


def test_discovery_response_rejects_negative_counts(
    discovery_result,
):
    invalid = replace(
        discovery_result,
        candidate_count=-1,
    )

    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(
            invalid
        )


def test_option_quote_supports_both_validation_methods(
    discovery_result,
):
    quote = (
        discovery_result.opportunities[0]
        .opportunity.long_quote
    )

    from_object = OptionQuoteResponse.model_validate(
        quote
    )

    from_dictionary = OptionQuoteResponse.model_validate(
        quote.model_dump()
    )

    assert from_object == from_dictionary


def test_discovery_response_is_frozen(
    discovery_result,
):
    response = OpportunityDiscoveryResponse.model_validate(
        discovery_result
    )

    with pytest.raises(ValidationError):
        response.symbol = "OTHER"


@pytest.mark.parametrize(
    "schema",
    [
        SpreadAnalysisResponse,
        SpreadOpportunityResponse,
        RankedOpportunityResponse,
        OpportunityDiscoveryResponse,
    ],
)
def test_opportunity_json_schema_generation(schema):
    generated = schema.model_json_schema()

    assert generated["type"] == "object"
    assert generated["properties"]

# ============================================================
# Quality response consistency
# ============================================================


def quality_response_data(discovery_result):
    return OpportunityDiscoveryResponse.model_validate(
        discovery_result
    ).model_dump(mode="json")


def test_quality_response_preserves_domain_summary(
    discovery_result,
):
    response = OpportunityDiscoveryResponse.model_validate(
        discovery_result
    )

    expected = discovery_result.quality

    for field in (
        "original_contract_count",
        "eligible_contract_count",
        "rejected_contract_count",
        "underlying_observation",
        "underlying_age_seconds",
        "chain_age_seconds",
        "max_chain_age_seconds",
        "max_underlying_age_seconds",
        "effective_max_quote_age_seconds",
    ):
        assert getattr(response.quality, field) == getattr(
            expected, field
        )


def test_quality_response_is_mandatory(discovery_result):
    data = quality_response_data(discovery_result)

    del data["quality"]

    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(data)


@pytest.mark.parametrize(
    "field,value",
    [
        ("original_contract_count", -1),
        ("eligible_contract_count", -1),
        ("rejected_contract_count", -1),
        ("eligible_contract_count", 999),
        ("rejected_contract_count", 999),
        ("chain_age_seconds", -1),
        ("chain_age_seconds", 31),
        ("underlying_age_seconds", -1),
        ("underlying_age_seconds", 31),
        ("max_chain_age_seconds", -1),
        ("max_underlying_age_seconds", -1),
        ("effective_max_quote_age_seconds", -1),
    ],
)
def test_quality_response_rejects_invalid_fields(
    discovery_result,
    field,
    value,
):
    data = quality_response_data(discovery_result)

    data["quality"][field] = value

    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(data)


@pytest.mark.parametrize(
    "field",
    [
        "chain_age_seconds",
        "underlying_age_seconds",
        "max_chain_age_seconds",
        "max_underlying_age_seconds",
        "effective_max_quote_age_seconds",
    ],
)
@pytest.mark.parametrize(
    "value",
    [float("nan"), float("inf"), float("-inf")],
)
def test_quality_response_rejects_nonfinite_values(
    discovery_result,
    field,
    value,
):
    data = quality_response_data(discovery_result)

    data["quality"][field] = value

    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(data)


@pytest.mark.parametrize(
    "field,value",
    [
        ("contract_count", 999),
        ("underlying_price", 999.0),
        ("symbol", "OTHER"),
    ],
)
def test_quality_response_rejects_discovery_mismatch(
    discovery_result,
    field,
    value,
):
    data = quality_response_data(discovery_result)

    data[field] = value

    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(data)


@pytest.mark.parametrize(
    "value",
    [True, None],
)
def test_quality_response_rejects_unverified_delay_status(
    discovery_result,
    value,
):
    data = quality_response_data(discovery_result)

    data["quality"]["underlying_observation"][
        "is_delayed"
    ] = value

    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(data)


def test_quality_response_rejects_unsupported_price_basis(
    discovery_result,
):
    data = quality_response_data(discovery_result)

    data["quality"]["underlying_observation"][
        "basis"
    ] = "bid_ask_midpoint"

    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(data)


@pytest.mark.parametrize(
    "reasons",
    [
        [],
        [{"reason": "stale", "count": 0}],
        [{"reason": "stale", "count": -1}],
        [{"reason": "stale", "count": 2}],
        [{"reason": "", "count": 1}],
        [
            {"reason": "stale", "count": 1},
            {"reason": "stale", "count": 1},
        ],
    ],
)
def test_quality_response_rejects_invalid_reason_counts(
    discovery_result,
    reasons,
):
    data = quality_response_data(discovery_result)

    quality = data["quality"]

    quality["eligible_contract_count"] -= 1
    quality["rejected_contract_count"] = 1
    quality["contract_rejection_counts"] = reasons

    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(data)


def test_quality_response_allows_overlapping_reasons(
    discovery_result,
):
    data = quality_response_data(discovery_result)

    data["scan_diagnostics"] = None
    quality = data["quality"]

    quality["eligible_contract_count"] -= 1
    quality["rejected_contract_count"] = 1

    quality["contract_rejection_counts"] = [
        {"reason": "option_quote_stale", "count": 1},
        {"reason": "unsupported_multiplier", "count": 1},
    ]

    response = OpportunityDiscoveryResponse.model_validate(
        data
    )

    assert response.quality.rejected_contract_count == 1

    assert len(
        response.quality.contract_rejection_counts
    ) == 2


# SCAN DIAGNOSTICS INTEGRATION TESTS


def test_scan_diagnostics_serialization(discovery_result):
    response = OpportunityDiscoveryResponse.model_validate(discovery_result)
    counts = response.scan_diagnostics
    assert counts is not None
    assert counts.filtered_contract_count == 6
    assert counts.potential_pair_count == counts.evaluated_pair_count == 12
    assert counts.successful_opportunity_count == response.candidate_count
    assert counts.evaluated_pair_count == counts.successful_opportunity_count + counts.rejected_pair_count
    assert response.model_dump(mode="json")["scan_diagnostics"]["rejected_pair_count"] == counts.rejected_pair_count


@pytest.mark.parametrize("field", [
    "filtered_contract_count", "potential_pair_count", "evaluated_pair_count",
    "missing_implied_volatility_count", "invalid_expiration_count",
    "calculation_rejection_count", "successful_opportunity_count", "rejected_pair_count",
])
def test_scan_diagnostics_reject_inconsistent_counts(discovery_result, field):
    data = OpportunityDiscoveryResponse.model_validate(discovery_result).model_dump()
    data["scan_diagnostics"][field] += 1
    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(data)


def test_scan_diagnostics_reject_inconsistent_candidate_count(discovery_result):
    data = OpportunityDiscoveryResponse.model_validate(discovery_result).model_dump()
    data["candidate_count"] += 1
    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(data)


# RANKING API DIAGNOSTICS REGRESSION TESTS

def test_ranking_diagnostics_serialization(discovery_result):
    response = OpportunityDiscoveryResponse.model_validate(discovery_result)
    counts = response.ranking_diagnostics
    assert counts is not None
    assert counts.candidate_count == response.candidate_count
    assert counts.eligible_count == response.eligible_count
    assert counts.candidate_count == counts.eligible_count + counts.rejected_candidate_count
    assert sum(item.count for item in counts.rejection_counts) == counts.rejected_candidate_count
    assert response.model_dump(mode="json")["ranking_diagnostics"] is not None


@pytest.mark.parametrize("field", ["candidate_count", "eligible_count", "rejected_candidate_count"])
def test_ranking_diagnostics_reject_inconsistent_counts(discovery_result, field):
    data = OpportunityDiscoveryResponse.model_validate(discovery_result).model_dump(mode="json")
    data["ranking_diagnostics"][field] += 1
    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(data)


def test_ranking_diagnostics_reject_duplicate_reasons():
    from app.schemas.opportunities import RankingDiagnosticsResponse
    with pytest.raises(ValidationError, match="Duplicate ranking rejection"):
        RankingDiagnosticsResponse.model_validate({
            "candidate_count": 2, "eligible_count": 0,
            "rejected_candidate_count": 2,
            "rejection_counts": [
                {"reason": "insufficient_probability", "count": 1},
                {"reason": "insufficient_probability", "count": 1},
            ],
        })


@pytest.mark.parametrize("reason,count", [("unknown", 1), ("missing_volume", 0), ("missing_volume", True)])
def test_ranking_diagnostics_reject_invalid_reason_count(reason, count):
    from app.schemas.opportunities import RankingRejectionCountResponse
    with pytest.raises(ValidationError):
        RankingRejectionCountResponse(reason=reason, count=count)


@pytest.mark.parametrize("field", ["expected_net_pnl", "expected_return_on_risk", "net_max_profit", "net_max_loss", "total_cost", "economics", "net_probability_of_profit"])
def test_response_rejects_inconsistent_economics(discovery_result, field):
    candidate = discovery_result.opportunities[0].opportunity
    if field in ("net_max_profit", "net_max_loss", "total_cost"):
        candidate = replace(candidate, economics=replace(candidate.economics,
            **{field: getattr(candidate.economics, field) + 1.0}))
    elif field in ("economics", "net_probability_of_profit"):
        candidate = replace(candidate, **{field: None})
    else:
        candidate = replace(candidate, **{field: getattr(candidate, field) + 1.0})
    with pytest.raises(ValidationError):
        SpreadOpportunityResponse.model_validate(candidate)


@pytest.mark.parametrize("field", ["economics", "net_probability_of_profit"])
def test_economic_fields_required_in_json_schema(field):
    assert field in SpreadOpportunityResponse.model_json_schema()["required"]


@pytest.mark.parametrize("missing", [True, False])
def test_applied_policy_required(discovery_result, missing):
    data = quality_response_data(discovery_result)
    if missing:
        del data["applied_policy"]
    else:
        data["applied_policy"] = None
    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(data)


@pytest.mark.parametrize("field,value", [
    ("maximum_loss", 0.01),
    ("minimum_volume", 501),
    ("minimum_open_interest", 2001),
    ("maximum_leg_spread_pct", 0.0),
])
def test_response_rejects_policy_violation(discovery_result, field, value):
    data = quality_response_data(discovery_result)
    data["applied_policy"][field] = value
    with pytest.raises(ValidationError, match="violates applied policy"):
        OpportunityDiscoveryResponse.model_validate(data)


def test_response_rejects_profile_mismatch(discovery_result):
    data = quality_response_data(discovery_result)
    data["opportunities"][0]["profile"] = "balanced"
    with pytest.raises(ValidationError, match="Ranking profile differs"):
        OpportunityDiscoveryResponse.model_validate(data)


def test_response_rejects_trade_profitability_violation(discovery_result):
    data = quality_response_data(discovery_result)
    data["applied_policy"]["research_mode"] = False
    data["applied_policy"]["minimum_expected_net_pnl"] = 1000000.0
    with pytest.raises(ValidationError, match="violates applied policy"):
        OpportunityDiscoveryResponse.model_validate(data)


@pytest.mark.parametrize("field", [
    "invalid_expiration_count", "unsupported_contract_count",
    "expired_count", "insufficient_remaining_time_count",
])
@pytest.mark.parametrize("value", [-1, True, 1.5, "1"])
def test_expiration_diagnostics_strict_counts(discovery_result, field, value):
    data = OpportunityDiscoveryResponse.model_validate(discovery_result).model_dump()
    data["scan_diagnostics"]["expiration_rejection_counts"][field] = value
    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(data)


def test_expiration_diagnostics_contract_bound(discovery_result):
    data = OpportunityDiscoveryResponse.model_validate(discovery_result).model_dump()
    data["scan_diagnostics"]["expiration_rejection_counts"]["expired_count"] = 1
    with pytest.raises(ValidationError, match="Expiration and filtered counts"):
        OpportunityDiscoveryResponse.model_validate(data)


def test_expiration_diagnostics_required_when_scan_present(discovery_result):
    data = OpportunityDiscoveryResponse.model_validate(discovery_result).model_dump()
    del data["scan_diagnostics"]["expiration_rejection_counts"]
    with pytest.raises(ValidationError):
        OpportunityDiscoveryResponse.model_validate(data)
