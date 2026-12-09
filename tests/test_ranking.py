from dataclasses import replace

import pytest
from tests.support.market_quality import standard_contract_metadata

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
    expiration = date(2027, 1, 4)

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
            underlying_symbol="SPY",
            contract_symbol=symbol,
            option_type=option_type,
            strike=strike,
            expiration=expiration,
            metadata=standard_contract_metadata("SPY"),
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
        underlying_symbol="SPY",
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
            research_mode=True,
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
            research_mode=True,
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
            research_mode=True,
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
            research_mode=True,
            minimum_probability_of_profit=1.0,
            maximum_loss=10000,
            minimum_volume=0,
            minimum_open_interest=0,
        ),
    )

    assert all(
        item.opportunity.net_probability_of_profit >= 1.0
        for item in ranked
    )


def test_maximum_loss_filter(opportunities):
    ranked = rank_opportunities(
        opportunities,
        config=RankingConfig(
            research_mode=True,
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
            research_mode=True,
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
            research_mode=True,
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


def test_zero_maximum_leg_spread_accepts_locked_quotes(
    opportunities,
):
    locked_opportunities = []

    for opportunity in opportunities:
        locked_opportunities.append(
            replace(
                opportunity,
                long_quote=opportunity.long_quote.model_copy(
                    update={
                        "ask": opportunity.long_quote.bid,
                    }
                ),
                short_quote=opportunity.short_quote.model_copy(
                    update={
                        "ask": opportunity.short_quote.bid,
                    }
                ),
            )
        )

    ranked = rank_opportunities(
        locked_opportunities,
        config=RankingConfig(
            research_mode=True,
            minimum_probability_of_profit=0.0,
            maximum_loss=10000,
            minimum_volume=0,
            minimum_open_interest=0,
            maximum_leg_spread_pct=0.0,
        ),
    )

    assert ranked

    assert all(
        item.liquidity_score == 100.0
        for item in ranked
    )


def test_zero_maximum_leg_spread_rejects_wide_quotes(
    opportunities,
):
    ranked = rank_opportunities(
        opportunities,
        config=RankingConfig(
            research_mode=True,
            minimum_probability_of_profit=0.0,
            maximum_loss=10000,
            minimum_volume=0,
            minimum_open_interest=0,
            maximum_leg_spread_pct=0.0,
        ),
    )

    assert ranked == []


# RANKING DIAGNOSTICS REGRESSION TESTS


@pytest.mark.parametrize("profile", list(RankingProfile))
def test_ranking_diagnostics_parity(opportunities, profile):
    ordinary = rank_opportunities(opportunities, profile=profile)
    result = rank_opportunities(
        opportunities, profile=profile, return_diagnostics=True,
    )
    assert isinstance(ordinary, list)
    assert result.opportunities == tuple(ordinary)
    counts = result.diagnostics
    assert counts.candidate_count == len(opportunities)
    assert counts.eligible_count == len(ordinary)
    assert counts.candidate_count == counts.eligible_count + counts.rejected_candidate_count
    assert sum(item.count for item in counts.rejection_counts) == counts.rejected_candidate_count


@pytest.mark.parametrize("reason", [
    "insufficient_probability", "excessive_maximum_loss",
    "missing_volume", "missing_open_interest", "insufficient_volume",
    "insufficient_open_interest", "unavailable_bid_ask_spread",
    "excessive_bid_ask_spread",
])
def test_ranking_diagnostics_rejection_reason(opportunities, reason):
    candidate = opportunities[0]
    config = RankingConfig(research_mode=True, minimum_probability_of_profit=0, maximum_loss=10000)
    if reason == "insufficient_probability":
        candidate = replace(candidate, net_probability_of_profit=0, probability_of_profit=0.0)
        config = replace(config, minimum_probability_of_profit=0.5)
    elif reason == "excessive_maximum_loss":
        config = replace(config, maximum_loss=0.01)
    else:
        updates = {
            "missing_volume": {"volume": None},
            "missing_open_interest": {"open_interest": None},
            "insufficient_volume": {"volume": 0},
            "insufficient_open_interest": {"open_interest": 0},
            "unavailable_bid_ask_spread": {"bid": 0, "ask": 0},
            "excessive_bid_ask_spread": {"bid": 1, "ask": 10},
        }[reason]
        candidate = replace(candidate, long_quote=candidate.long_quote.model_copy(update=updates))
    result = rank_opportunities([candidate], config=config, return_diagnostics=True)
    assert result.opportunities == ()
    assert result.diagnostics.rejected_candidate_count == 1
    assert [(item.reason.value, item.count) for item in result.diagnostics.rejection_counts] == [(reason, 1)]


def test_ranking_diagnostics_first_rejection(opportunities):
    candidate = replace(opportunities[0], net_probability_of_profit=0, probability_of_profit=0.0)
    candidate = replace(candidate, long_quote=candidate.long_quote.model_copy(update={"volume": None}))
    result = rank_opportunities([candidate], return_diagnostics=True)
    assert [(item.reason.value, item.count) for item in result.diagnostics.rejection_counts] == [("insufficient_probability", 1)]


def test_ranking_diagnostics_empty():
    result = rank_opportunities([], return_diagnostics=True)
    assert result.opportunities == result.diagnostics.rejection_counts == ()
    assert result.diagnostics.candidate_count == result.diagnostics.eligible_count == result.diagnostics.rejected_candidate_count == 0


def test_ranking_diagnostics_invalid_flag():
    with pytest.raises(ValueError, match="return_diagnostics"):
        rank_opportunities([], return_diagnostics=1)


# Economic eligibility regressions

def economic_test_config(**kwargs):
    return replace(RankingConfig(minimum_probability_of_profit=0,
        maximum_loss=10000, minimum_volume=0, minimum_open_interest=0), **kwargs)


def reason(candidate, policy):
    result = rank_opportunities([candidate], config=policy, return_diagnostics=True)
    return [r.reason.value for r in result.diagnostics.rejection_counts]


def test_missing_economics(opportunities):
    assert reason(replace(opportunities[0], economics=None), economic_test_config(research_mode=True)) == ["invalid_economics"]


def test_negative_ev_trade_vs_research(opportunities):
    original = opportunities[0]
    candidate = replace(original, expected_net_pnl=-1.0,
        expected_gross_pnl=-1.0 + original.economics.total_cost,
        expected_return_on_risk=-1.0 / original.economics.net_max_loss)
    assert reason(candidate, economic_test_config()) == ["insufficient_expected_net_pnl"]
    assert reason(candidate, economic_test_config(research_mode=True)) == []


def test_net_loss_gate(opportunities):
    candidate = opportunities[0]
    assert reason(candidate, economic_test_config(maximum_loss=candidate.economics.net_max_loss / 2)) == ["excessive_maximum_loss"]


def test_net_pop_gate(opportunities):
    candidate = replace(opportunities[0], net_probability_of_profit=0., probability_of_profit=0.0)
    assert reason(candidate, economic_test_config(minimum_probability_of_profit=.5)) == ["insufficient_probability"]


@pytest.mark.parametrize("field", ["minimum_expected_net_pnl", "minimum_expected_return_on_risk", "minimum_net_credit"])
@pytest.mark.parametrize("value", [-1, float("nan"), True])
def test_invalid_threshold(field, value):
    with pytest.raises(ValueError):
        rank_opportunities([], config=economic_test_config(**{field: value}))


@pytest.mark.parametrize("research_mode", [False, True])
@pytest.mark.parametrize("field", ["expected_net_pnl", "expected_return_on_risk", "net_max_profit", "net_max_loss", "total_cost", "net_probability_of_profit"])
def test_ranking_rejects_inconsistent_economics(opportunities, research_mode, field):
    candidate = opportunities[0]
    if field in ("net_max_profit", "net_max_loss", "total_cost"):
        candidate = replace(candidate, economics=replace(candidate.economics,
            **{field: getattr(candidate.economics, field) + 1.0}))
    elif field == "net_probability_of_profit":
        candidate = replace(candidate, net_probability_of_profit=-0.1)
    else:
        candidate = replace(candidate, **{field: getattr(candidate, field) + 1.0})
    assert reason(candidate, economic_test_config(research_mode=research_mode)) == ["invalid_economics"]
