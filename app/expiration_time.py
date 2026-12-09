"""Fractional model expiration timing for supported standard options."""
from dataclasses import dataclass
from datetime import date, datetime, timezone

from app.data.options import OptionContract
from app.data.product_policy import ProductPolicy, resolve_product_policy
from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import EXCHANGE_TIMEZONE, exchange_date


class ExpirationTimeError(ValueError):
    """Contract timing cannot be resolved under the supported model."""


@dataclass(frozen=True)
class ExpirationTiming:
    evaluated_at: datetime
    valuation_expiry_at: datetime
    calendar_dte: int
    remaining_seconds: float

    @property
    def fractional_days(self) -> float:
        return self.remaining_seconds / 86400

    @property
    def time_to_expiry(self) -> float:
        return self.remaining_seconds / (365 * 86400)

    @property
    def expired(self) -> bool:
        return self.remaining_seconds == 0


def resolve_expiration_timing(
    contract: OptionContract, *, evaluated_at: datetime
) -> ExpirationTiming:
    """Resolve model time, not legal expiration or broker execution deadlines."""
    if not isinstance(evaluated_at, datetime) or evaluated_at.utcoffset() is None:
        raise ValueError("Evaluation timestamp must include a timezone.")
    policy = resolve_product_policy(contract)

    return _resolve_policy_expiration_timing(
        policy,
        expiration=contract.expiration,
        evaluated_at=evaluated_at,
    )


def _resolve_policy_expiration_timing(
    policy: ProductPolicy,
    *,
    expiration: date,
    evaluated_at: datetime,
) -> ExpirationTiming:
    """Calculate model timing after instrument eligibility is established.

    This internal calculation does not establish contract eligibility.
    Callers must independently verify the instrument before invoking it.
    """
    if not isinstance(policy, ProductPolicy):
        raise TypeError("Expected ProductPolicy.")

    if type(expiration) is not date:
        raise ValueError("Expiration must be a date.")

    if (
        not isinstance(evaluated_at, datetime)
        or evaluated_at.utcoffset() is None
    ):
        raise ValueError("Evaluation timestamp must include a timezone.")

    instant = evaluated_at.astimezone(timezone.utc)
    day = expiration
    session = get_market_session(MarketCalendar.NYSE, day)
    if session is None:
        raise ExpirationTimeError("Expiration date has no scheduled equity session.")
    cutoff = datetime.combine(day, policy.regular_model_cutoff, EXCHANGE_TIMEZONE)
    expiry = min(session.market_close, cutoff.astimezone(timezone.utc))
    if expiry <= session.market_open:
        raise ExpirationTimeError("Model cutoff precedes the trading window.")
    return ExpirationTiming(
        evaluated_at=instant,
        valuation_expiry_at=expiry,
        calendar_dte=(day - exchange_date(instant)).days,
        remaining_seconds=max(0.0, (expiry - instant).total_seconds()),
    )
