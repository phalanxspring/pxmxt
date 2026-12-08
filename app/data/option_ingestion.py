"""Provider-independent option-chain ingestion diagnostics."""

from enum import StrEnum

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class OptionQuoteRejectionReason(StrEnum):
    """Reasons an option quote cannot be safely normalized."""

    MISSING_BID = "missing_bid"
    MISSING_ASK = "missing_ask"

    INVALID_BID = "invalid_bid"
    INVALID_ASK = "invalid_ask"

    NEGATIVE_BID = "negative_bid"
    NEGATIVE_ASK = "negative_ask"

    NONFINITE_BID = "nonfinite_bid"
    NONFINITE_ASK = "nonfinite_ask"

    CROSSED_MARKET = "crossed_market"


class RejectedOptionQuote(BaseModel):
    """Diagnostic record for an identified but unusable quote."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        allow_inf_nan=False,
    )

    contract_symbol: str = Field(
        min_length=1,
        strict=True,
    )

    reasons: tuple[
        OptionQuoteRejectionReason, ...
    ] = Field(min_length=1)

    observed_bid: float | None = Field(
        default=None,
        strict=True,
    )

    observed_ask: float | None = Field(
        default=None,
        strict=True,
    )

    @field_validator("contract_symbol")
    @classmethod
    def normalize_contract_symbol(
        cls,
        value: str,
    ) -> str:
        value = value.strip().upper()

        if not value:
            raise ValueError(
                "Rejected contract symbol cannot be empty."
            )

        return value

    @model_validator(mode="after")
    def validate_rejection(self):
        if len(self.reasons) != len(set(self.reasons)):
            raise ValueError(
                "Duplicate quote rejection reasons."
            )

        reason = OptionQuoteRejectionReason
        reasons = set(self.reasons)

        side_rules = (
            (
                "bid",
                self.observed_bid,
                {
                    reason.MISSING_BID,
                    reason.INVALID_BID,
                    reason.NONFINITE_BID,
                },
                reason.NEGATIVE_BID,
            ),
            (
                "ask",
                self.observed_ask,
                {
                    reason.MISSING_ASK,
                    reason.INVALID_ASK,
                    reason.NONFINITE_ASK,
                },
                reason.NEGATIVE_ASK,
            ),
        )

        for side, observed, unavailable, negative in side_rules:
            side_reasons = reasons.intersection(
                unavailable | {negative}
            )

            if len(side_reasons) > 1:
                raise ValueError(
                    f"Conflicting {side} rejection reasons."
                )

            if reasons.intersection(unavailable):
                if observed is not None:
                    raise ValueError(
                        f"Unavailable {side} cannot have "
                        "an observed price."
                    )

            if negative in reasons:
                if observed is None or observed >= 0:
                    raise ValueError(
                        f"Negative {side} rejection requires "
                        "a negative observed price."
                    )

            elif observed is not None and 0 > observed:
                raise ValueError(
                    f"Unreported negative {side} price."
                )

        if reason.CROSSED_MARKET in reasons:
            if len(reasons) != 1:
                raise ValueError(
                    "Crossed-market rejection cannot be "
                    "combined with invalid-side reasons."
                )

        if (
            OptionQuoteRejectionReason.CROSSED_MARKET
            in self.reasons
        ):
            if (
                self.observed_bid is None
                or self.observed_ask is None
                or self.observed_bid < 0
                or self.observed_ask < 0
                or not self.observed_bid > self.observed_ask
            ):
                raise ValueError(
                    "Crossed-market rejection requires "
                    "nonnegative bid and ask values "
                    "with bid greater than ask."
                )

        return self


class OptionChainIngestionReport(BaseModel):
    """Accounting for contracts received from a provider."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        allow_inf_nan=False,
    )

    provider_reported_contract_count: int | None = Field(
        default=None,
        ge=0,
        strict=True,
    )

    raw_contract_count: int = Field(
        ge=0,
        strict=True,
    )

    excluded_contract_count: int = Field(
        ge=0,
        strict=True,
    )

    normalized_contract_count: int = Field(
        ge=0,
        strict=True,
    )

    rejected_quotes: tuple[RejectedOptionQuote, ...] = ()

    @property
    def quarantined_contract_count(self):
        """Number of contracts rejected during ingestion."""

        return len(self.rejected_quotes)

    @property
    def in_scope_contract_count(self):
        """Number of contracts within the requested scope."""

        return (
            self.raw_contract_count
            - self.excluded_contract_count
        )

    @model_validator(mode="after")
    def validate_accounting(self):
        if (
            self.provider_reported_contract_count
            is not None
            and self.provider_reported_contract_count
            != self.raw_contract_count
        ):
            raise ValueError(
                "Provider-reported contract count does "
                "not match the raw contract count."
            )

        if (
            self.raw_contract_count
            != self.excluded_contract_count
            + self.normalized_contract_count
            + self.quarantined_contract_count
        ):
            raise ValueError(
                "Inconsistent option-chain ingestion counts."
            )

        symbols = [
            quote.contract_symbol
            for quote in self.rejected_quotes
        ]

        if len(symbols) != len(set(symbols)):
            raise ValueError(
                "Duplicate rejected contract symbols."
            )

        return self
