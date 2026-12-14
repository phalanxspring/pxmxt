
"""Validated API requests for option opportunity discovery."""

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.analytics.ranking import (
    RankingConfig,
    RankingProfile,
)
from app.analytics.spreads import Strategy
from app.analytics.scanner import SUPPORTED_STRATEGIES
from app.analytics.standalone import SingleStrategy
from app.data.resource_limits import (
    DEFAULT_MAX_OPTION_STRIKES,
)
from app.services.opportunity_discovery import (
    OpportunityDiscoveryConfig,
    SingleDiscoveryConfig,
)


class OpportunityDiscoveryRequest(BaseModel):
    """Bounded parameters for an opportunity discovery request."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        allow_inf_nan=False,
        validate_default=True,
    )

    strategies: tuple[Strategy, ...] = Field(
        default=("bull_put", "bear_call"),
        min_length=1,
        max_length=4,
    )

    profile: RankingProfile = (
        RankingProfile.HIGH_PROBABILITY_INCOME
    )

    quantity: int = Field(
        default=1,
        ge=1,
        le=100,
    )

    min_dte: int = Field(
        default=7,
        ge=0,
        le=365,
    )

    max_dte: int = Field(
        default=60,
        ge=0,
        le=365,
    )

    minimum_remaining_seconds: float = Field(
        default=0.0,
        ge=0.0,
        le=31536000.0,
        description="Minimum remaining model valuation time in seconds.",
    )

    minimum_probability_of_profit: float = Field(
        default=0.60,
        ge=0.0,
        le=1.0,
    )

    research_mode: bool = Field(
        default=False,
        description="Bypass profitability gates only; risk, net POP and liquidity limits remain active.",
    )
    minimum_expected_net_pnl: float = Field(default=0.0, ge=0.0)
    minimum_expected_return_on_risk: float = Field(default=0.0, ge=0.0)
    minimum_net_credit: float = Field(
        default=0.0, ge=0.0,
        description="Minimum net position credit in dollars for credit spreads only.",
    )

    maximum_loss: float = Field(
        default=500.0,
        gt=0.0,
        le=100000.0,
        description=(
            "Maximum net expiration loss for the "
            "entire position, including modeled costs."
        ),
    )

    minimum_volume: int = Field(
        default=50,
        ge=0,
        le=1000000,
    )

    minimum_open_interest: int = Field(
        default=500,
        ge=0,
        le=1000000,
    )

    maximum_leg_spread_pct: float = Field(
        default=15.0,
        ge=0.0,
        le=100.0,
    )

    max_quote_age_seconds: float = Field(
        default=30.0,
        ge=0.0,
        le=30.0,
    )

    risk_free_rate: float = Field(
        default=0.0,
        ge=-0.10,
        le=0.25,
    )

    dividend_yield: float = Field(
        default=0.0,
        ge=0.0,
        le=0.25,
    )

    commission_per_contract_per_leg: float = Field(
        default=0.0,
        ge=0.0,
        le=25.0,
    )

    strike_count: int = Field(
        default=20,
        ge=1,
        le=DEFAULT_MAX_OPTION_STRIKES,
    )

    limit: int = Field(
        default=25,
        ge=1,
        le=100,
    )

    @field_validator("min_dte", "max_dte", "minimum_remaining_seconds", mode="before")
    @classmethod
    def reject_boolean_time(cls, value):
        if isinstance(value, bool):
            raise ValueError("Time parameters must be numeric.")
        return value

    @model_validator(mode="after")
    def validate_request(self):
        """Validate relationships between request fields."""

        if self.max_dte < self.min_dte:
            raise ValueError(
                "max_dte cannot be less than min_dte."
            )

        if len(set(self.strategies)) != len(self.strategies):
            raise ValueError(
                "Duplicate strategies are not permitted."
            )

        return self

    def to_config(self) -> OpportunityDiscoveryConfig:
        """Convert validated API input into domain configuration."""

        ranking = RankingConfig(
            research_mode=self.research_mode,
            minimum_expected_net_pnl=self.minimum_expected_net_pnl,
            minimum_expected_return_on_risk=self.minimum_expected_return_on_risk,
            minimum_net_credit=self.minimum_net_credit,
            minimum_probability_of_profit=(
                self.minimum_probability_of_profit
            ),
            maximum_loss=self.maximum_loss,
            minimum_volume=self.minimum_volume,
            minimum_open_interest=(
                self.minimum_open_interest
            ),
            maximum_leg_spread_pct=(
                self.maximum_leg_spread_pct
            ),
        )

        return self._config_type()(
            strategies=self.strategies,
            profile=self.profile,
            ranking=ranking,
            quantity=self.quantity,
            risk_free_rate=self.risk_free_rate,
            dividend_yield=self.dividend_yield,
            commission_per_contract_per_leg=(
                self.commission_per_contract_per_leg
            ),
            min_dte=self.min_dte,
            max_dte=self.max_dte,
            minimum_remaining_seconds=self.minimum_remaining_seconds,
            max_quote_age_seconds=(
                self.max_quote_age_seconds
            ),
            strike_count=self.strike_count,
            limit=self.limit,
        )

    @staticmethod
    def _config_type():
        return OpportunityDiscoveryConfig


class SingleDiscoveryRequest(OpportunityDiscoveryRequest):
    """Standalone screening under the same bounded filters as verticals."""

    strategies: tuple[SingleStrategy, ...] = Field(
        default=("long_call", "long_put"), min_length=1, max_length=4,
    )

    @staticmethod
    def _config_type():
        return SingleDiscoveryConfig


class AllDiscoveryRequest(OpportunityDiscoveryRequest):
    # Leave capacity for both directions of each vertical and standalone legs.
    strategies: tuple[Strategy, ...] = Field(default=SUPPORTED_STRATEGIES, min_length=4, max_length=4)
    strike_count: int = Field(default=16, ge=1, le=DEFAULT_MAX_OPTION_STRIKES)
    max_dte: int = Field(default=60, ge=0, le=60)
