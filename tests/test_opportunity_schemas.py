
"""Serialization tests for opportunity discovery API schemas."""

import json

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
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
    2026, 12, 6, 20, 0,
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
                    underlying_symbol="TEST",
                    contract_symbol=symbol,
                    option_type=option_type,
                    strike=strike,
                    expiration=EXPIRATION,
                    multiplier=100,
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
        underlying_symbol="TEST",
        underlying_price=100.0,
        as_of=NOW,
        contracts=quotes,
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
            minimum_probability_of_profit=0.0,
            maximum_loss=10000.0,
        ),
        commission_per_contract_per_leg=0.65,
    )

    result = service.discover(
        "TEST",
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

    assert data["symbol"] == "TEST"

    assert data["chain_as_of"] == (
        "2026-12-06T20:00:00Z"
    )

    assert data["evaluated_at"] == (
        "2026-12-06T20:00:00Z"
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
        opportunities=(),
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
