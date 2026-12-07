
from dataclasses import dataclass
from enum import Enum
from math import isfinite

from app.analytics.scanner import SpreadOpportunity
from app.data.filters import bid_ask_spread_pct


class RankingProfile(str, Enum):
    HIGH_PROBABILITY_INCOME = "high_probability_income"
    BALANCED = "balanced"
    MAXIMUM_EXPECTED_VALUE = "maximum_expected_value"


@dataclass(frozen=True)
class RankingConfig:
    minimum_probability_of_profit: float = 0.60
    maximum_loss: float = 500.0
    minimum_volume: int = 50
    minimum_open_interest: int = 500
    maximum_leg_spread_pct: float = 15.0


@dataclass(frozen=True)
class RankedOpportunity:
    opportunity: SpreadOpportunity
    profile: RankingProfile
    score: float
    probability_score: float
    expected_value_score: float
    return_on_risk_score: float
    liquidity_score: float


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, value))


def _liquidity_score(opportunity, config):
    quotes = (
        opportunity.long_quote,
        opportunity.short_quote,
    )

    leg_scores = []

    for quote in quotes:
        if quote.volume is None or quote.open_interest is None:
            return 0.0

        spread_pct = bid_ask_spread_pct(quote)

        if spread_pct is None:
            return 0.0

        spread_score = _clamp(
            100.0 * (
                1.0 - spread_pct / config.maximum_leg_spread_pct
            )
        )

        volume_score = _clamp(
            quote.volume / max(config.minimum_volume * 4, 1) * 100
        )

        open_interest_score = _clamp(
            quote.open_interest
            / max(config.minimum_open_interest * 4, 1)
            * 100
        )

        size_score = _clamp(
            (quote.bid_size + quote.ask_size) / 20 * 100
        )

        leg_score = (
            spread_score * 0.40
            + volume_score * 0.20
            + open_interest_score * 0.25
            + size_score * 0.15
        )

        leg_scores.append(leg_score)

    return min(leg_scores)


def _normalize_return(value: float) -> float:
    return _clamp(50.0 + value * 100.0)


def _normalize_expected_value(value: float, risk: float) -> float:
    if risk <= 0:
        return 0.0

    return _clamp(50.0 + (value / risk) * 100.0)


def _eligible(opportunity, config):
    if opportunity.probability_of_profit < (
        config.minimum_probability_of_profit
    ):
        return False

    if opportunity.analysis.max_loss > config.maximum_loss:
        return False

    for quote in (
        opportunity.long_quote,
        opportunity.short_quote,
    ):
        # Missing liquidity measurements must never qualify a trade.
        if quote.volume is None or quote.open_interest is None:
            return False

        if quote.volume < config.minimum_volume:
            return False

        if quote.open_interest < config.minimum_open_interest:
            return False

        spread_pct = bid_ask_spread_pct(quote)

        if (
            spread_pct is None
            or spread_pct > config.maximum_leg_spread_pct
        ):
            return False

    return True


def rank_opportunities(
    opportunities: list[SpreadOpportunity],
    *,
    profile: RankingProfile | str = (
        RankingProfile.HIGH_PROBABILITY_INCOME
    ),
    config: RankingConfig = RankingConfig(),
) -> list[RankedOpportunity]:
    """
    Filter and rank spread opportunities.

    High-probability income:
        50% probability
        25% expected return on risk
        15% expected value
        10% liquidity

    Balanced:
        30% probability
        30% expected return on risk
        25% expected value
        15% liquidity

    Maximum expected value:
        50% expected value
        25% expected return on risk
        15% probability
        10% liquidity

    All scores range from 0 to 100.
    """

    try:
        profile = RankingProfile(profile)
    except ValueError as exc:
        raise ValueError("Unsupported ranking profile.") from exc

    if not all(
        isfinite(value)
        for value in (
            config.minimum_probability_of_profit,
            config.maximum_loss,
            config.maximum_leg_spread_pct,
        )
    ):
        raise ValueError("Ranking thresholds must be finite.")

    if not 0.0 <= config.minimum_probability_of_profit <= 1.0:
        raise ValueError("Minimum POP must be between 0 and 1.")

    if config.maximum_loss <= 0:
        raise ValueError("Maximum loss must be positive.")

    if config.minimum_volume < 0 or config.minimum_open_interest < 0:
        raise ValueError("Liquidity thresholds cannot be negative.")

    if config.maximum_leg_spread_pct <= 0:
        raise ValueError("Maximum spread percentage must be positive.")

    ranked = []

    for opportunity in opportunities:
        if not _eligible(opportunity, config):
            continue

        probability_score = _clamp(
            opportunity.probability_of_profit * 100
        )

        expected_value_score = _normalize_expected_value(
            opportunity.expected_net_pnl,
            opportunity.analysis.max_loss,
        )

        return_on_risk_score = _normalize_return(
            opportunity.expected_return_on_risk
        )

        liquidity_score = _liquidity_score(
            opportunity,
            config,
        )

        if profile == RankingProfile.HIGH_PROBABILITY_INCOME:
            score = (
                probability_score * 0.50
                + return_on_risk_score * 0.25
                + expected_value_score * 0.15
                + liquidity_score * 0.10
            )

        elif profile == RankingProfile.BALANCED:
            score = (
                probability_score * 0.30
                + return_on_risk_score * 0.30
                + expected_value_score * 0.25
                + liquidity_score * 0.15
            )

        else:
            score = (
                expected_value_score * 0.50
                + return_on_risk_score * 0.25
                + probability_score * 0.15
                + liquidity_score * 0.10
            )

        ranked.append(
            RankedOpportunity(
                opportunity=opportunity,
                profile=profile,
                score=_clamp(score),
                probability_score=probability_score,
                expected_value_score=expected_value_score,
                return_on_risk_score=return_on_risk_score,
                liquidity_score=liquidity_score,
            )
        )

    ranked.sort(
        key=lambda item: (
            -item.score,
            -item.opportunity.probability_of_profit,
            item.opportunity.expiration,
        )
    )

    return ranked
