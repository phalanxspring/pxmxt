
"""API response schemas for option opportunity discovery."""

from datetime import date, datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

from app.analytics.economics import validate_opportunity_economics
from app.analytics.standalone import SingleLeg
from app.analytics.ranking import (
    RankingConfig, RankingProfile, RankingRejectionReason,
    opportunity_rejection_reason,
)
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


class SpreadEconomicsResponse(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True, allow_inf_nan=False)

    gross_max_profit: float = Field(gt=0)
    gross_max_loss: float = Field(gt=0)
    gross_breakeven: float = Field(gt=0)
    commission_cost: float = Field(ge=0)
    additional_cost: float = Field(ge=0)
    total_cost: float = Field(ge=0)
    cost_per_share: float = Field(ge=0)
    net_max_profit: float
    net_max_loss: float = Field(gt=0)
    net_breakeven: float | None = Field(gt=0)
    net_return_on_risk: float
    positive_profit_possible: bool


class AppliedRankingPolicyResponse(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True, allow_inf_nan=False)

    research_mode: bool
    minimum_expected_net_pnl: float = Field(ge=0)
    minimum_expected_return_on_risk: float = Field(ge=0)
    minimum_net_credit: float = Field(ge=0)
    minimum_probability_of_profit: float = Field(ge=0, le=1)
    maximum_loss: float = Field(gt=0)
    minimum_volume: int = Field(ge=0)
    minimum_open_interest: int = Field(ge=0)
    maximum_leg_spread_pct: float = Field(ge=0)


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

    net_probability_of_profit: float = Field(
        ge=0, le=1,
        description="Model-estimated probability of positive expiration P&L after modeled costs.",
    )
    economics: SpreadEconomicsResponse

    worthless_probability: float | None = Field(default=None,ge=0,le=1)
    max_profit_probability: float | None = Field(default=None,ge=0,le=1)
    probability_volatility: float

    expected_gross_pnl: float
    commission_cost: float
    expected_net_pnl: float

    expected_return_on_risk: float
    risk_reward_ratio: float

    greeks_per_share: dict[str, float]
    greeks_total: dict[str, float]


    @model_validator(mode="after")
    def validate_economic_consistency(self):
        validate_opportunity_economics(self)
        return self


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


class ExpirationRejectionCountsResponse(BaseModel):
    """Exclusive contract rejections after ordinary scanner filters."""

    model_config = ConfigDict(frozen=True, from_attributes=True, extra="forbid")

    invalid_expiration_count: int = Field(ge=0, strict=True)
    unsupported_contract_count: int = Field(ge=0, strict=True)
    expired_count: int = Field(ge=0, strict=True)
    insufficient_remaining_time_count: int = Field(ge=0, strict=True)


class ScanDiagnosticsResponse(BaseModel):
    """Accounting for a completed strategy-specific pair scan."""

    model_config = ConfigDict(frozen=True, from_attributes=True)

    filtered_contract_count: int = Field(ge=0, strict=True)
    potential_pair_count: int = Field(ge=0, strict=True)
    evaluated_pair_count: int = Field(ge=0, strict=True)
    missing_implied_volatility_count: int = Field(ge=0, strict=True)
    invalid_expiration_count: int = Field(ge=0, strict=True)
    calculation_rejection_count: int = Field(ge=0, strict=True)
    successful_opportunity_count: int = Field(ge=0, strict=True)
    rejected_pair_count: int = Field(ge=0, strict=True)
    expiration_rejection_counts: ExpirationRejectionCountsResponse

    @model_validator(mode="after")
    def validate_pair_counts(self):
        if self.rejected_pair_count != (
            self.missing_implied_volatility_count
            + self.invalid_expiration_count
            + self.calculation_rejection_count
        ):
            raise ValueError("Inconsistent pair rejection counts.")
        if self.potential_pair_count != self.evaluated_pair_count:
            raise ValueError("Incomplete pair evaluation.")
        if self.evaluated_pair_count != (
            self.successful_opportunity_count + self.rejected_pair_count
        ):
            raise ValueError("Inconsistent evaluated pair counts.")
        return self


class RankingRejectionCountResponse(BaseModel):
    model_config = ConfigDict(frozen=True, from_attributes=True)

    reason: RankingRejectionReason
    count: int = Field(gt=0, strict=True)


class RankingDiagnosticsResponse(BaseModel):
    """Exclusive first-rejection accounting for ranking candidates."""

    model_config = ConfigDict(frozen=True, from_attributes=True)

    candidate_count: int = Field(ge=0, strict=True)
    eligible_count: int = Field(ge=0, strict=True)
    rejected_candidate_count: int = Field(ge=0, strict=True)
    rejection_counts: tuple[RankingRejectionCountResponse, ...]

    @model_validator(mode="after")
    def validate_counts(self):
        if self.candidate_count != self.eligible_count + self.rejected_candidate_count:
            raise ValueError("Inconsistent ranking candidate counts.")
        if sum(item.count for item in self.rejection_counts) != self.rejected_candidate_count:
            raise ValueError("Inconsistent ranking rejection counts.")
        reasons = [item.reason for item in self.rejection_counts]
        if len(reasons) != len(set(reasons)):
            raise ValueError("Duplicate ranking rejection reasons.")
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
    scan_diagnostics: ScanDiagnosticsResponse | None = None
    ranking_diagnostics: RankingDiagnosticsResponse | None = None
    applied_policy: AppliedRankingPolicyResponse

    opportunities: tuple[RankedOpportunityResponse, ...]

    @model_validator(mode="after")
    def validate_discovery_quality(self):
        if not (
            self.returned_count == len(self.opportunities)
            and self.returned_count <= self.eligible_count <= self.candidate_count
        ):
            raise ValueError("Inconsistent discovery opportunity counts.")

        if self.ranking_diagnostics is not None:
            ranking = self.ranking_diagnostics
            if (ranking.candidate_count != self.candidate_count
                    or ranking.eligible_count != self.eligible_count):
                raise ValueError("Ranking and discovery counts differ.")

        if self.scan_diagnostics is not None:
            counts = self.scan_diagnostics
            if counts.filtered_contract_count > self.quality.eligible_contract_count:
                raise ValueError("Scanner filtered count exceeds quality-approved contracts.")
            if (counts.filtered_contract_count
                    + sum(counts.expiration_rejection_counts.model_dump().values())
                    > self.quality.eligible_contract_count):
                raise ValueError("Expiration and filtered counts exceed quality-approved contracts.")
            if counts.successful_opportunity_count != self.candidate_count:
                raise ValueError("Scanner and discovery candidate counts differ.")

        if (
            self.contract_count
            != self.quality.original_contract_count
        ):
            raise ValueError(
                "Discovery and quality contract counts differ."
            )

        policy = RankingConfig(**self.applied_policy.model_dump())
        for item in self.opportunities:
            if item.profile != self.profile:
                raise ValueError("Ranking profile differs from discovery profile.")
            reason = opportunity_rejection_reason(item.opportunity, policy)
            if reason is not None:
                raise ValueError(f"Opportunity violates applied policy: {reason.value}.")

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

class SingleDiscoveryResponse(BaseModel):
    """Only bounded legs may qualify. Unbounded comparisons are always excluded."""

    model_config = ConfigDict(frozen=True, allow_inf_nan=False)
    symbol: str
    evaluated_at: datetime
    chain_as_of: datetime
    underlying_price: float = Field(gt=0)
    profile: RankingProfile
    quality: OpportunityQualitySummaryResponse
    applied_policy: AppliedRankingPolicyResponse
    candidate_count: int = Field(ge=0)
    eligible_count: int = Field(ge=0)
    rejected: dict[str, int]
    opportunities: tuple[SingleLeg, ...]
    excluded_unbounded_research: tuple[SingleLeg, ...]

    @model_validator(mode="after")
    def validate_inclusion(self):
        from app.analytics.standalone import rejection
        if self.eligible_count + sum(self.rejected.values()) != self.candidate_count:
            raise ValueError("Standalone accounting mismatch")
        if len(self.opportunities) > self.eligible_count or any(
            rejection(item, self.applied_policy) for item in self.opportunities
        ):
            raise ValueError("Invalid standalone inclusion")
        if self.excluded_unbounded_research and (
            not self.applied_policy.research_mode or any(
                x.strategy != "short_call" or x.maximum_loss is not None
                for x in self.excluded_unbounded_research
            )
        ):
            raise ValueError("Invalid comparison")
        return self


class AllDiscoveryResponse(BaseModel):
    """Bounded merged view of validated spread and standalone results."""

    model_config = ConfigDict(frozen=True, allow_inf_nan=False)
    symbol: str
    evaluated_at: datetime
    chain_as_of: datetime
    underlying_price: float = Field(gt=0)
    profile: RankingProfile
    quality: OpportunityQualitySummaryResponse
    applied_policy: AppliedRankingPolicyResponse
    candidate_count: int = Field(ge=0)
    eligible_count: int = Field(ge=0)
    scanned_strategies: tuple[str, ...]
    opportunities: tuple[RankedOpportunityResponse | SingleLeg, ...]
