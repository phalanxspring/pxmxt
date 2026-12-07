
from dataclasses import replace

import pytest

from app.analytics.ranking import (
    RankingConfig,
    RankingProfile,
    _liquidity_score,
    rank_opportunities,
)
from app.analytics.scanner import scan_opportunities


@pytest.fixture
def opportunities():
    from datetime import date, datetime, timedelta, timezone

    from app.data.options import OptionChain, OptionContract, OptionQuote

    now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
    expiration = date(2027, 1, 2)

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
        contract = OptionContract(
            underlying_symbol="TEST",
            contract_symbol=symbol,
            option_type=option_type,
            strike=strike,
            expiration=expiration,
        )

        quotes.append(
            OptionQuote(
                contract=contract,
                bid=bid,
                ask=ask,
                bid_size=20,
                ask_size=20,
                volume=500,
                open_interest=2000,
                implied_volatility=0.25,
                underlying_price=100,
                quote_timestamp=now,
                source="test",
            )
        )

    chain = OptionChain(
        underlying_symbol="TEST",
        underlying_price=100,
        as_of=now,
        contracts=quotes,
    )

    return scan_opportunities(
        chain,
        min_volume=0,
        min_open_interest=0,
        now=now,
    )


def test_default_profile_is_high_probability_income(opportunities):
    ranked = rank_opportunities(
        opportunities,
        config=RankingConfig(
            minimum_probability_of_profit=0.0,
            maximum_loss=10000,
            minimum_volume=0,
            minimum_open_interest=0,
        ),
    )

    assert ranked
    assert all(
        item.profile == RankingProfile.HIGH_PROBABILITY_INCOME
        for item in ranked
    )


@pytest.mark.parametrize(
    "profile",
    [
        RankingProfile.HIGH_PROBABILITY_INCOME,
        RankingProfile.BALANCED,
        RankingProfile.MAXIMUM_EXPECTED_VALUE,
    ],
)
def test_all_profiles_return_scores_between_zero_and_100(
    opportunities,
    profile,
):
    ranked = rank_opportunities(
        opportunities,
        profile=profile,
        config=RankingConfig(
            minimum_probability_of_profit=0.0,
            maximum_loss=10000,
            minimum_volume=0,
            minimum_open_interest=0,
        ),
    )

    assert ranked

    for item in ranked:
        assert 0 <= item.score <= 100
        assert 0 <= item.probability_score <= 100
        assert 0 <= item.expected_value_score <= 100
        assert 0 <= item.return_on_risk_score <= 100
        assert 0 <= item.liquidity_score <= 100


def test_results_are_sorted_highest_score_first(opportunities):
    ranked = rank_opportunities(
        opportunities,
        config=RankingConfig(
            minimum_probability_of_profit=0.0,
            maximum_loss=10000,
            minimum_volume=0,
            minimum_open_interest=0,
        ),
    )

    scores = [item.score for item in ranked]

    assert scores == sorted(scores, reverse=True)


def test_minimum_probability_filter(opportunities):
    ranked = rank_opportunities(
        opportunities,
        config=RankingConfig(
            minimum_probability_of_profit=1.0,
            maximum_loss=10000,
            minimum_volume=0,
            minimum_open_interest=0,
        ),
    )

    assert all(
        item.opportunity.probability_of_profit >= 1.0
        for item in ranked
    )


def test_maximum_loss_filter(opportunities):
    ranked = rank_opportunities(
        opportunities,
        config=RankingConfig(
            minimum_probability_of_profit=0.0,
            maximum_loss=1.0,
            minimum_volume=0,
            minimum_open_interest=0,
        ),
    )

    assert ranked == []


def test_minimum_volume_filter(opportunities):
    ranked = rank_opportunities(
        opportunities,
        config=RankingConfig(
            minimum_probability_of_profit=0.0,
            maximum_loss=10000,
            minimum_volume=10000,
            minimum_open_interest=0,
        ),
    )

    assert ranked == []


@pytest.mark.parametrize("field", ["volume", "open_interest"])
def test_unknown_liquidity_rejects_opportunity(opportunities, field):
    opportunity = opportunities[0]

    incomplete_quote = opportunity.long_quote.model_copy(
        update={field: None},
    )
    incomplete_opportunity = replace(
        opportunity,
        long_quote=incomplete_quote,
    )

    ranked = rank_opportunities(
        [incomplete_opportunity],
        config=RankingConfig(
            minimum_probability_of_profit=0.0,
            maximum_loss=10000,
            minimum_volume=0,
            minimum_open_interest=0,
        ),
    )

    assert ranked == []


def test_invalid_profile_is_rejected(opportunities):
    with pytest.raises(ValueError, match="Unsupported ranking profile"):
        rank_opportunities(
            opportunities,
            profile="unknown",
        )


def test_invalid_configuration_is_rejected(opportunities):
    with pytest.raises(ValueError, match="Maximum loss"):
        rank_opportunities(
            opportunities,
            config=RankingConfig(maximum_loss=0),
        )


@pytest.mark.parametrize(
    ("leg", "field"),
    [
        ("long_quote", "volume"),
        ("long_quote", "open_interest"),
        ("short_quote", "volume"),
        ("short_quote", "open_interest"),
    ],
)
def test_liquidity_score_returns_zero_for_unknown_measurements(
    opportunities,
    leg,
    field,
):
    opportunity = opportunities[0]
    quote = getattr(opportunity, leg)
    updated_quote = quote.model_copy(update={field: None})
    updated_opportunity = replace(
        opportunity,
        **{leg: updated_quote},
    )

    score = _liquidity_score(
        updated_opportunity,
        RankingConfig(),
    )

    assert score == 0.0
