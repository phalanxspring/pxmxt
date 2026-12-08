"""Provider-independent validation of raw option bid and ask prices."""

from dataclasses import dataclass
import math

from app.data.option_ingestion import (
    OptionQuoteRejectionReason as Reason,
    RejectedOptionQuote,
)


@dataclass(frozen=True)
class OptionPriceAssessment:
    """Classification of an option's observed market prices."""

    bid: float | None
    ask: float | None
    reasons: tuple[Reason, ...]

    @property
    def eligible(self) -> bool:
        return not self.reasons

    def to_rejection(
        self,
        contract_symbol: str,
    ) -> RejectedOptionQuote:
        """Construct a diagnostic record for an invalid quote."""

        if self.eligible:
            raise ValueError(
                "An eligible quote cannot be quarantined."
            )

        return RejectedOptionQuote(
            contract_symbol=contract_symbol,
            reasons=self.reasons,
            observed_bid=self.bid,
            observed_ask=self.ask,
        )


def _classify_side(
    value: object,
    *,
    missing: Reason,
    invalid: Reason,
    negative: Reason,
    nonfinite: Reason,
) -> tuple[float | None, Reason | None]:
    """Classify one observed price without repairing it."""

    if value is None:
        return None, missing

    if isinstance(value, bool):
        return None, invalid

    if not isinstance(value, (int, float, str)):
        return None, invalid

    try:
        number = float(value)
    except OverflowError:
        return None, nonfinite
    except (TypeError, ValueError):
        return None, invalid

    if not math.isfinite(number):
        return None, nonfinite

    if number < 0:
        return number, negative

    return number, None


def assess_option_prices(
    bid: object,
    ask: object,
) -> OptionPriceAssessment:
    """Assess raw prices and identify all applicable defects."""

    observed_bid, bid_reason = _classify_side(
        bid,
        missing=Reason.MISSING_BID,
        invalid=Reason.INVALID_BID,
        negative=Reason.NEGATIVE_BID,
        nonfinite=Reason.NONFINITE_BID,
    )

    observed_ask, ask_reason = _classify_side(
        ask,
        missing=Reason.MISSING_ASK,
        invalid=Reason.INVALID_ASK,
        negative=Reason.NEGATIVE_ASK,
        nonfinite=Reason.NONFINITE_ASK,
    )

    reasons = tuple(
        reason
        for reason in (bid_reason, ask_reason)
        if reason is not None
    )

    if not reasons:
        if observed_bid is None or observed_ask is None:
            raise RuntimeError(
                "Valid price assessment has missing prices."
            )

        if observed_bid > observed_ask:
            reasons = (Reason.CROSSED_MARKET,)

    return OptionPriceAssessment(
        bid=observed_bid,
        ask=observed_ask,
        reasons=reasons,
    )
