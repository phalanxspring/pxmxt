
"""API response schemas for option opportunity discovery."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.analytics.ranking import RankingProfile
from app.analytics.spreads import Strategy
from app.schemas.market_data import OptionQuoteResponse


class SpreadAnalysisResponse(BaseModel):
    """Quantitative analysis of a vertical option spread."""

    model_config = ConfigDict(
        frozen=True,
        from_attributes=True,
        allow_inf_nan=False,
    )

    strategy: Strategy
    option_type: Literal["call", "put"]

    long_strike: float
    short_strike: float

    long_premium: float
    short_premium: float

    net_credit: float = Field(
        description=(
            "Net premium per share. Positive represents "
            "a credit; negative represents a debit."
        )
    )

    max_profit: float = Field(
        description=(
            "Gross maximum expiration profit for the "
            "entire position, excluding commissions."
        )
    )

    max_loss: float = Field(
        description=(
            "Gross maximum expiration loss for the "
            "entire position, excluding commissions."
        )
    )

    breakeven: float = Field(
        description=(
            "Expiration breakeven price before commissions."
        )
    )

    risk_reward_ratio: float = Field(
        description="Gross maximum profit divided by maximum loss."
    )

    quantity: int
    multiplier: int


class SpreadOpportunityResponse(BaseModel):
    """Evaluated vertical spread opportunity."""

    model_config = ConfigDict(
        frozen=True,
        from_attributes=True,
        allow_inf_nan=False,
    )

    strategy: Strategy
    expiration: date

    long_quote: OptionQuoteResponse
    short_quote: OptionQuoteResponse

    analysis: SpreadAnalysisResponse

    probability_of_profit: float = Field(
        ge=0.0,
        le=1.0,
        description=(
            "Model-estimated probability of gross expiration "
            "profit, not an empirically calibrated win rate."
        ),
    )

    probability_volatility: float

    expected_gross_pnl: float
    commission_cost: float
    expected_net_pnl: float

    expected_return_on_risk: float
    risk_reward_ratio: float

    greeks_per_share: dict[str, float]
    greeks_total: dict[str, float]


class RankedOpportunityResponse(BaseModel):
    """An evaluated opportunity and its ranking scores."""

    model_config = ConfigDict(
        frozen=True,
        from_attributes=True,
        allow_inf_nan=False,
    )

    opportunity: SpreadOpportunityResponse

    profile: RankingProfile

    score: float = Field(ge=0.0, le=100.0)

    probability_score: float
    expected_value_score: float
    return_on_risk_score: float
    liquidity_score: float


class OpportunityDiscoveryResponse(BaseModel):
    """Ranked opportunities and discovery metadata."""

    model_config = ConfigDict(
        frozen=True,
        from_attributes=True,
        allow_inf_nan=False,
    )

    symbol: str
    underlying_price: float

    chain_as_of: datetime
    evaluated_at: datetime

    profile: RankingProfile

    contract_count: int = Field(ge=0)
    candidate_count: int = Field(ge=0)
    eligible_count: int = Field(ge=0)
    returned_count: int = Field(ge=0)

    opportunities: tuple[RankedOpportunityResponse, ...]
