"""Regression tests for applied market-data policy binding."""

from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
from inspect import signature

import pytest

from app.data.market_data_quality import (
    MarketDataQualityConfig,
)
from app.data.options import (
    OptionChain,
    OptionContract,
    OptionQuote,
)
from app.services.opportunity_diagnostics import (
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


def make_chain():
    contracts = []

    for age in (0, 1, 5, 15, 30, 60):
        contracts.append(
            OptionQuote(
                contract=OptionContract(
                    underlying_symbol="SPY",
                    contract_symbol=f"SPY_AGE_{age}",
                    option_type="put",
                    strike=700.0,
                    expiration=(
                        NOW.date()
                        + timedelta(days=30)
                    ),
                    multiplier=100,
                    metadata=(
                        standard_contract_metadata(
                            "SPY"
                        )
                    ),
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
        )

    return OptionChain(
        underlying_symbol="SPY",
        underlying_price=725.0,
        as_of=NOW,
        contracts=contracts,
        metadata=valid_chain_metadata(),
        underlying_observations=(
            valid_underlying_observations(
                "SPY",
                721.96,
                NOW,
            )
        ),
    )


def prepare(config):
    return prepare_opportunity_input(
        make_chain(),
        evaluated_at=NOW,
        config=config,
    )


def test_default_policy_preserved():
    prepared = prepare_opportunity_input(
        make_chain(),
        evaluated_at=NOW,
    )

    assert (
        prepared.quality_config
        == MarketDataQualityConfig()
    )


def test_exact_applied_policy_preserved():
    config = MarketDataQualityConfig(
        max_chain_age_seconds=5,
        max_underlying_age_seconds=10,
        max_option_quote_age_seconds=15,
    )

    prepared = prepare(config)

    assert prepared.quality_config is config


def test_prepared_policy_cannot_be_reassigned():
    prepared = prepare(
        MarketDataQualityConfig()
    )

    with pytest.raises(FrozenInstanceError):
        prepared.quality_config = (
            MarketDataQualityConfig(
                max_option_quote_age_seconds=300,
            )
        )


def test_applied_policy_is_immutable():
    prepared = prepare(
        MarketDataQualityConfig()
    )

    with pytest.raises(FrozenInstanceError):
        prepared.quality_config.max_option_quote_age_seconds = 300


def test_diagnostics_accepts_only_prepared_input():
    parameters = tuple(
        signature(
            summarize_opportunity_quality
        ).parameters
    )

    assert parameters == ("prepared",)


@pytest.mark.parametrize(
    "limit,eligible_count",
    [
        (0, 1),
        (1, 2),
        (5, 3),
        (15, 4),
        (30, 5),
    ],
)
def test_diagnostics_reports_applied_quote_policy(
    limit,
    eligible_count,
):
    config = MarketDataQualityConfig(
        max_option_quote_age_seconds=limit,
    )

    prepared = prepare(config)

    result = summarize_opportunity_quality(
        prepared
    )

    assert (
        result.effective_max_quote_age_seconds
        == limit
    )

    assert (
        result.eligible_contract_count
        == eligible_count
    )

    assert (
        result.rejected_contract_count
        == 6 - eligible_count
    )


@pytest.mark.parametrize(
    "chain_limit,underlying_limit",
    [
        (0, 0),
        (1, 2),
        (5, 10),
        (15, 20),
        (30, 30),
    ],
)
def test_diagnostics_reports_applied_snapshot_policy(
    chain_limit,
    underlying_limit,
):
    config = MarketDataQualityConfig(
        max_chain_age_seconds=chain_limit,
        max_underlying_age_seconds=underlying_limit,
    )

    result = summarize_opportunity_quality(
        prepare(config)
    )

    assert (
        result.max_chain_age_seconds
        == chain_limit
    )

    assert (
        result.max_underlying_age_seconds
        == underlying_limit
    )


@pytest.mark.parametrize(
    "replacement_limit",
    [0, 1, 5, 15, 30, 300],
)
def test_external_policy_override_rejected(
    replacement_limit,
):
    prepared = prepare(
        MarketDataQualityConfig(
            max_option_quote_age_seconds=5,
        )
    )

    replacement = MarketDataQualityConfig(
        max_option_quote_age_seconds=(
            replacement_limit
        ),
    )

    with pytest.raises(TypeError):
        summarize_opportunity_quality(
            prepared,
            config=replacement,
        )


def test_independent_preparations_keep_own_policies():
    strict = prepare(
        MarketDataQualityConfig(
            max_option_quote_age_seconds=1,
        )
    )

    normal = prepare(
        MarketDataQualityConfig(
            max_option_quote_age_seconds=30,
        )
    )

    strict_result = summarize_opportunity_quality(
        strict
    )

    normal_result = summarize_opportunity_quality(
        normal
    )

    assert strict_result.eligible_contract_count == 2
    assert normal_result.eligible_contract_count == 5

    assert (
        strict_result.effective_max_quote_age_seconds
        == 1
    )

    assert (
        normal_result.effective_max_quote_age_seconds
        == 30
    )

    assert (
        summarize_opportunity_quality(strict)
        == strict_result
    )


def test_policy_binding_preserves_price_provenance():
    prepared = prepare(
        MarketDataQualityConfig()
    )

    result = summarize_opportunity_quality(
        prepared
    )

    assert (
        result.underlying_observation.price
        == 721.96
    )

    assert (
        result.underlying_observation.observed_at
        == NOW
    )


def test_policy_binding_preserves_original_snapshot():
    chain = make_chain()

    original = chain.model_dump()

    prepared = prepare_opportunity_input(
        chain,
        evaluated_at=NOW,
        config=MarketDataQualityConfig(
            max_option_quote_age_seconds=5,
        ),
    )

    summarize_opportunity_quality(prepared)

    assert chain.model_dump() == original
