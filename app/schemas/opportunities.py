
"""API response schemas for option opportunity discovery."""

from datetime import date, datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

from app.analytics.ranking import RankingProfile
from app.analytics.spreads import Strategy
from app.data.option_ingestion import OptionChainIngestionReport
from app.data.underlying_price import UnderlyingPriceObservation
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


class ContractRejectionCountResponse(BaseModel):
    """Number of contracts affected by one quality rejection reason."""

    model_config = ConfigDict(
        frozen=True,
        from_attributes=True,
        allow_inf_nan=False,
    )

    reason: str = Field(min_length=1)
    count: int = Field(gt=0)


class OpportunityQualitySummaryResponse(BaseModel):
    """Market-data quality diagnostics for a successful scan."""

    model_config = ConfigDict(
        frozen=True,
        from_attributes=True,
        allow_inf_nan=False,
    )

    original_contract_count: int = Field(ge=0)

    eligible_contract_count: int = Field(
        ge=0,
        description=(
            "Contracts passing compatibility and freshness checks "
            "before scanner and ranking filters."
        ),
    )

    rejected_contract_count: int = Field(ge=0)

    contract_rejection_counts: tuple[
        ContractRejectionCountResponse, ...
    ] = Field(
        description=(
            "Rejection counts by reason. A contract may have "
            "multiple reasons, so counts may overlap."
        ),
    )

    underlying_observation: UnderlyingPriceObservation

    underlying_age_seconds: float = Field(ge=0)
    chain_age_seconds: float = Field(ge=0)

    max_chain_age_seconds: float = Field(ge=0)
    max_underlying_age_seconds: float = Field(ge=0)
    effective_max_quote_age_seconds: float = Field(ge=0)
    ingestion_report: OptionChainIngestionReport | None = Field(
        default=None,
        description=(
            "Provider ingestion accounting before analytical quality "
            "filtering. Includes raw, excluded, normalized, and "
            "quarantined contract information when available."
        ),
    )

    @model_validator(mode="after")
    def validate_quality_consistency(self):
        if self.original_contract_count != (
            self.eligible_contract_count
            + self.rejected_contract_count
        ):
            raise ValueError(
                "Inconsistent quality contract counts."
            )

        if (
            self.ingestion_report is not None
            and self.ingestion_report.normalized_contract_count
            != self.original_contract_count
        ):
            raise ValueError(
                "Ingestion normalized contract count must match "
                "the original analytical contract count."
            )

        reasons = [
            item.reason
            for item in self.contract_rejection_counts
        ]

        if len(reasons) != len(set(reasons)):
            raise ValueError(
                "Duplicate contract rejection reasons."
            )

        if any(
            item.count > self.rejected_contract_count
            for item in self.contract_rejection_counts
        ):
            raise ValueError(
                "Rejection reason count exceeds rejected contracts."
            )

        if sum(
            item.count
            for item in self.contract_rejection_counts
        ) < self.rejected_contract_count:
            raise ValueError(
                "Insufficient contract rejection diagnostics."
            )

        if self.chain_age_seconds > self.max_chain_age_seconds:
            raise ValueError(
                "Chain age exceeds applied quality limit."
            )

        if (
            self.underlying_age_seconds
            > self.max_underlying_age_seconds
        ):
            raise ValueError(
                "Underlying age exceeds applied quality limit."
            )

        if self.underlying_observation.is_delayed is not False:
            raise ValueError(
                "Underlying observation must not be delayed."
            )

        if self.underlying_observation.basis.value != "last_trade":
            raise ValueError(
                "Unsupported underlying observation basis."
            )

        return self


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

    quality: OpportunityQualitySummaryResponse

    opportunities: tuple[RankedOpportunityResponse, ...]

    @model_validator(mode="after")
    def validate_discovery_quality(self):
        if (
            self.contract_count
            != self.quality.original_contract_count
        ):
            raise ValueError(
                "Discovery and quality contract counts differ."
            )

        observation = self.quality.underlying_observation

        if self.symbol != observation.symbol:
            raise ValueError(
                "Discovery and observation symbols differ."
            )

        if self.underlying_price != observation.price:
            raise ValueError(
                "Discovery and observation prices differ."
            )

        return self
