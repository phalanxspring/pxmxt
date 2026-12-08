
from collections import Counter
from dataclasses import dataclass
from enum import Enum
from math import isfinite

from app.analytics.economics import validate_opportunity_economics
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
    research_mode: bool = False
    minimum_expected_net_pnl: float = 0.0
    minimum_expected_return_on_risk: float = 0.0
    minimum_net_credit: float = 0.0


@dataclass(frozen=True)
class RankedOpportunity:
    opportunity: SpreadOpportunity
    profile: RankingProfile
    score: float
    probability_score: float
    expected_value_score: float
    return_on_risk_score: float
    liquidity_score: float


class RankingRejectionReason(str, Enum):
    INSUFFICIENT_PROBABILITY = "insufficient_probability"
    EXCESSIVE_MAXIMUM_LOSS = "excessive_maximum_loss"
    INVALID_ECONOMICS = "invalid_economics"
    NO_POSITIVE_PROFIT = "no_positive_profit"
    INSUFFICIENT_EXPECTED_NET_PNL = "insufficient_expected_net_pnl"
    INSUFFICIENT_EXPECTED_RETURN = "insufficient_expected_return"
    INSUFFICIENT_NET_CREDIT = "insufficient_net_credit"
    MISSING_VOLUME = "missing_volume"
    MISSING_OPEN_INTEREST = "missing_open_interest"
    INSUFFICIENT_VOLUME = "insufficient_volume"
    INSUFFICIENT_OPEN_INTEREST = "insufficient_open_interest"
    UNAVAILABLE_BID_ASK_SPREAD = "unavailable_bid_ask_spread"
    EXCESSIVE_BID_ASK_SPREAD = "excessive_bid_ask_spread"


@dataclass(frozen=True)
class RankingRejectionCount:
    reason: RankingRejectionReason
    count: int


@dataclass(frozen=True)
class RankingDiagnostics:
    candidate_count: int
    eligible_count: int
    rejected_candidate_count: int
    rejection_counts: tuple[RankingRejectionCount, ...]


@dataclass(frozen=True)
class RankingResult:
    opportunities: tuple[RankedOpportunity, ...]
    diagnostics: RankingDiagnostics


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

        if config.maximum_leg_spread_pct == 0:
            spread_score = (
                100.0 if spread_pct == 0 else 0.0
            )
        else:
            spread_score = _clamp(
                100.0 * (
                    1.0
                    - spread_pct / config.maximum_leg_spread_pct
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


def _rejection_reason(opportunity, config):
    reason = RankingRejectionReason
    economics = opportunity.economics
    pop = opportunity.net_probability_of_profit
    try:
        validate_opportunity_economics(opportunity)
    except ValueError:
        return reason.INVALID_ECONOMICS
    if pop < config.minimum_probability_of_profit:
        return reason.INSUFFICIENT_PROBABILITY
    if economics.net_max_loss > config.maximum_loss:
        return reason.EXCESSIVE_MAXIMUM_LOSS
    for quote in (opportunity.long_quote, opportunity.short_quote):
        if quote.volume is None:
            return reason.MISSING_VOLUME
        if quote.open_interest is None:
            return reason.MISSING_OPEN_INTEREST
        if quote.volume < config.minimum_volume:
            return reason.INSUFFICIENT_VOLUME
        if quote.open_interest < config.minimum_open_interest:
            return reason.INSUFFICIENT_OPEN_INTEREST
        spread_pct = bid_ask_spread_pct(quote)
        if spread_pct is None:
            return reason.UNAVAILABLE_BID_ASK_SPREAD
        if spread_pct > config.maximum_leg_spread_pct:
            return reason.EXCESSIVE_BID_ASK_SPREAD
    if not config.research_mode:
        if not economics.positive_profit_possible:
            return reason.NO_POSITIVE_PROFIT
        if (opportunity.expected_net_pnl <= 0 or
                opportunity.expected_net_pnl < config.minimum_expected_net_pnl):
            return reason.INSUFFICIENT_EXPECTED_NET_PNL
        if opportunity.expected_return_on_risk < config.minimum_expected_return_on_risk:
            return reason.INSUFFICIENT_EXPECTED_RETURN
        if opportunity.strategy in ("bull_put", "bear_call"):
            if economics.net_max_profit < config.minimum_net_credit:
                return reason.INSUFFICIENT_NET_CREDIT
    return None


def opportunity_rejection_reason(opportunity, config):
    """Apply the same eligibility rules at discovery and response boundaries."""
    return _rejection_reason(opportunity, config)


def _eligible(opportunity, config):
    return _rejection_reason(opportunity, config) is None


def rank_opportunities(
    opportunities: list[SpreadOpportunity],
    *,
    profile: RankingProfile | str = (
        RankingProfile.HIGH_PROBABILITY_INCOME
    ),
    config: RankingConfig = RankingConfig(),
    return_diagnostics: bool = False,
) -> list[RankedOpportunity] | RankingResult:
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

    if type(config.research_mode) is not bool:
        raise ValueError("research_mode must be boolean.")
    for value in (config.minimum_expected_net_pnl,
                  config.minimum_expected_return_on_risk,
                  config.minimum_net_credit):
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not isfinite(value) or value < 0):
            raise ValueError("Economic thresholds must be finite and nonnegative.")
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

    if any(type(value) is not int for value in
           (config.minimum_volume, config.minimum_open_interest)):
        raise ValueError("Liquidity thresholds must be integers.")
    if config.minimum_volume < 0 or config.minimum_open_interest < 0:
        raise ValueError("Liquidity thresholds cannot be negative.")

    if config.maximum_leg_spread_pct < 0:
        raise ValueError(
            "Maximum spread percentage cannot be negative."
        )

    if not isinstance(return_diagnostics, bool):
        raise ValueError("return_diagnostics must be a boolean.")

    ranked = []
    rejections = Counter()
    candidate_count = 0

    for opportunity in opportunities:
        candidate_count += 1
        reason = _rejection_reason(opportunity, config)
        if reason is not None:
            rejections[reason] += 1
            continue

        probability_score = _clamp(
            opportunity.net_probability_of_profit * 100
        )

        expected_value_score = _normalize_expected_value(
            opportunity.expected_net_pnl,
            opportunity.economics.net_max_loss,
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
            -item.opportunity.net_probability_of_profit,
            item.opportunity.expiration,
        )
    )

    if return_diagnostics:
        return RankingResult(
            opportunities=tuple(ranked),
            diagnostics=RankingDiagnostics(
                candidate_count=candidate_count,
                eligible_count=len(ranked),
                rejected_candidate_count=sum(rejections.values()),
                rejection_counts=tuple(
                    RankingRejectionCount(reason, rejections[reason])
                    for reason in RankingRejectionReason
                    if rejections[reason]
                ),
            ),
        )
    return ranked
