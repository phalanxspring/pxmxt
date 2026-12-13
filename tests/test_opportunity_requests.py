
"""Validation tests for opportunity discovery API requests."""

import pytest
from pydantic import ValidationError

from app.analytics.ranking import (
    RankingConfig,
    RankingProfile,
)
from app.schemas.opportunity_requests import (
    OpportunityDiscoveryRequest,
)
from app.services.opportunity_discovery import (
    OpportunityDiscoveryConfig,
)


def test_default_request_configuration():
    request = OpportunityDiscoveryRequest()

    assert request.to_config() == (
        OpportunityDiscoveryConfig(
            strike_count=20,
        )
    )


def test_custom_request_configuration():
    request = OpportunityDiscoveryRequest(
        strategies=("bull_call", "bear_put"),
        profile="maximum_expected_value",
        quantity=3,
        min_dte=10,
        max_dte=45,
        minimum_probability_of_profit=0.70,
        maximum_loss=1500.0,
        minimum_volume=100,
        minimum_open_interest=1000,
        maximum_leg_spread_pct=10.0,
        max_quote_age_seconds=15.0,
        risk_free_rate=0.04,
        dividend_yield=0.02,
        commission_per_contract_per_leg=0.65,
        strike_count=30,
        limit=10,
    )

    expected = OpportunityDiscoveryConfig(
        strategies=("bull_call", "bear_put"),
        profile=RankingProfile.MAXIMUM_EXPECTED_VALUE,
        ranking=RankingConfig(
            minimum_probability_of_profit=0.70,
            maximum_loss=1500.0,
            minimum_volume=100,
            minimum_open_interest=1000,
            maximum_leg_spread_pct=10.0,
        ),
        quantity=3,
        min_dte=10,
        max_dte=45,
        max_quote_age_seconds=15.0,
        risk_free_rate=0.04,
        dividend_yield=0.02,
        commission_per_contract_per_leg=0.65,
        strike_count=30,
        limit=10,
    )

    assert request.to_config() == expected


@pytest.mark.parametrize(
    "strategy",
    [
        "bull_put",
        "bear_call",
        "bull_call",
        "bear_put",
    ],
)
def test_request_supports_individual_strategies(strategy):
    request = OpportunityDiscoveryRequest(
        strategies=(strategy,),
    )

    assert request.to_config().strategies == (
        strategy,
    )


def test_request_supports_all_strategies():
    strategies = (
        "bull_put",
        "bear_call",
        "bull_call",
        "bear_put",
    )

    request = OpportunityDiscoveryRequest(
        strategies=strategies,
    )

    assert request.to_config().strategies == strategies


@pytest.mark.parametrize(
    "profile",
    list(RankingProfile),
)
def test_request_supports_all_ranking_profiles(profile):
    request = OpportunityDiscoveryRequest(
        profile=profile.value,
    )

    assert request.to_config().profile == profile


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("quantity", 0),
        ("quantity", 101),
        ("min_dte", -1),
        ("min_dte", 366),
        ("max_dte", 0),
        ("max_dte", 366),
        ("strike_count", 0),
        ("strike_count", 51),
        ("limit", 0),
        ("limit", 101),
        ("minimum_probability_of_profit", -0.01),
        ("minimum_probability_of_profit", 1.01),
        ("maximum_loss", 0.0),
        ("maximum_loss", -1.0),
        ("maximum_loss", 100001.0),
        ("minimum_volume", -1),
        ("minimum_volume", 1000001),
        ("minimum_open_interest", -1),
        ("minimum_open_interest", 1000001),
        ("maximum_leg_spread_pct", -0.01),
        ("maximum_leg_spread_pct", 100.01),
        ("max_quote_age_seconds", -1.0),
        ("max_quote_age_seconds", 30.001),
        ("max_quote_age_seconds", 60.0),
        ("max_quote_age_seconds", 120.0),
        ("max_quote_age_seconds", 300.0),
        ("max_quote_age_seconds", 301.0),
        ("risk_free_rate", -0.11),
        ("risk_free_rate", 0.26),
        ("dividend_yield", -0.01),
        ("dividend_yield", 0.26),
        ("commission_per_contract_per_leg", -0.01),
        ("commission_per_contract_per_leg", 25.01),
        ("profile", "unsupported"),
        ("strategies", ()),
        ("strategies", ("unsupported",)),
        ("strategies", ("bull_put", "bull_put")),
        (
            "strategies",
            (
                "bull_put",
                "bear_call",
                "bull_call",
                "bear_put",
                "bull_put",
            ),
        ),
    ],
)
def test_request_rejects_invalid_parameters(
    field,
    value,
):
    with pytest.raises(ValidationError):
        OpportunityDiscoveryRequest(
            **{field: value}
        )


def test_request_rejects_reversed_dte_range():
    with pytest.raises(
        ValidationError,
        match="max_dte cannot be less than min_dte",
    ):
        OpportunityDiscoveryRequest(
            min_dte=60,
            max_dte=30,
        )


def test_request_accepts_equal_dte_bounds():
    request = OpportunityDiscoveryRequest(
        min_dte=30,
        max_dte=30,
    )

    assert request.min_dte == request.max_dte


@pytest.mark.parametrize(
    "field",
    [
        "minimum_probability_of_profit",
        "maximum_loss",
        "maximum_leg_spread_pct",
        "max_quote_age_seconds",
        "risk_free_rate",
        "dividend_yield",
        "commission_per_contract_per_leg",
    ],
)
@pytest.mark.parametrize(
    "value",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
    ],
)
def test_request_rejects_nonfinite_values(
    field,
    value,
):
    with pytest.raises(ValidationError):
        OpportunityDiscoveryRequest(
            **{field: value}
        )


def test_request_accepts_lower_boundaries():
    request = OpportunityDiscoveryRequest(
        quantity=1,
        min_dte=1,
        max_dte=1,
        strike_count=1,
        limit=1,
        minimum_probability_of_profit=0.0,
        maximum_loss=0.01,
        minimum_volume=0,
        minimum_open_interest=0,
        maximum_leg_spread_pct=0.0,
        max_quote_age_seconds=0.0,
        risk_free_rate=-0.10,
        dividend_yield=0.0,
        commission_per_contract_per_leg=0.0,
    )

    assert request.to_config().quantity == 1
    assert request.to_config().strike_count == 1
    assert request.to_config().limit == 1


def test_request_accepts_upper_boundaries():
    request = OpportunityDiscoveryRequest(
        quantity=100,
        min_dte=365,
        max_dte=365,
        strike_count=50,
        limit=100,
        minimum_probability_of_profit=1.0,
        maximum_loss=100000.0,
        minimum_volume=1000000,
        minimum_open_interest=1000000,
        maximum_leg_spread_pct=100.0,
        max_quote_age_seconds=30.0,
        risk_free_rate=0.25,
        dividend_yield=0.25,
        commission_per_contract_per_leg=25.0,
    )

    assert request.to_config().quantity == 100
    assert request.to_config().strike_count == 50
    assert request.to_config().limit == 100


def test_request_rejects_unknown_parameters():
    with pytest.raises(ValidationError):
        OpportunityDiscoveryRequest(
            unexpected_parameter=True,
        )


def test_request_is_frozen():
    request = OpportunityDiscoveryRequest()

    with pytest.raises(ValidationError):
        request.quantity = 5


def test_request_json_round_trip():
    request = OpportunityDiscoveryRequest(
        strategies=("bull_put",),
        profile="balanced",
        strike_count=15,
    )

    restored = (
        OpportunityDiscoveryRequest.model_validate_json(
            request.model_dump_json()
        )
    )

    assert restored == request
    assert restored.to_config() == request.to_config()


def test_request_json_schema_generation():
    schema = (
        OpportunityDiscoveryRequest.model_json_schema()
    )

    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False

    properties = schema["properties"]

    assert properties["strike_count"]["default"] == 20
    assert properties["strike_count"]["minimum"] == 1
    assert properties["strike_count"]["maximum"] == 50

    assert properties["limit"]["maximum"] == 100
    assert properties["quantity"]["maximum"] == 100
