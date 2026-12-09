
from datetime import date, datetime, timezone

from app.market_time import exchange_date
from app.data.options import OptionChain, OptionQuote
from dataclasses import dataclass
from math import isfinite
from app.expiration_time import ExpirationTiming, ExpirationTimeError, resolve_expiration_timing
from app.data.product_policy import ProductPolicyError


def days_to_expiration(
    quote: OptionQuote,
    reference_date: date | None = None,
) -> int:
    if reference_date is None:
        reference_date = exchange_date()

    return (quote.contract.expiration - reference_date).days


def bid_ask_spread_pct(quote: OptionQuote) -> float | None:
    midpoint = (quote.bid + quote.ask) / 2

    if midpoint <= 0:
        return None

    return (quote.ask - quote.bid) / midpoint * 100


def filter_chain(
    chain: OptionChain,
    *,
    reference_date: date | None = None,
    option_type: str | None = None,
    min_dte: int = 7,
    max_dte: int = 60,
    min_volume: int = 50,
    min_open_interest: int = 500,
    max_spread_pct: float = 15.0,
    max_quote_age_seconds: float = 30.0,
    now: datetime | None = None,
) -> list[OptionQuote]:

    if option_type not in (None, "call", "put"):
        raise ValueError("option_type must be call, put, or None.")

    if min_dte < 0 or max_dte < min_dte:
        raise ValueError("Invalid DTE range.")

    if min_volume < 0 or min_open_interest < 0:
        raise ValueError("Volume and open interest thresholds cannot be negative.")

    if max_spread_pct < 0 or max_quote_age_seconds < 0:
        raise ValueError("Spread and quote-age limits cannot be negative.")

    if now is None:
        now = datetime.now(timezone.utc)

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Current time must include a timezone.")

    if reference_date is None:
        reference_date = exchange_date(now)

    filtered = []

    for quote in chain.contracts:
        dte = days_to_expiration(quote, reference_date)

        if not min_dte <= dte <= max_dte:
            continue

        if option_type and quote.contract.option_type != option_type:
            continue

        # Unknown liquidity is not evidence that a contract meets
        # the requested minimum thresholds.
        if quote.volume is None or quote.open_interest is None:
            continue

        if quote.volume < min_volume:
            continue

        if quote.open_interest < min_open_interest:
            continue

        spread_pct = bid_ask_spread_pct(quote)

        if spread_pct is None or spread_pct > max_spread_pct:
            continue

        age_seconds = (now.astimezone(timezone.utc) - quote.quote_timestamp.astimezone(timezone.utc)).total_seconds()

        # Reject future-dated quotes as well as stale quotes.
        if age_seconds < 0 or age_seconds > max_quote_age_seconds:
            continue

        filtered.append(quote)

    return filtered


@dataclass(frozen=True)
class TimedOptionQuote:
    quote: OptionQuote
    timing: ExpirationTiming


@dataclass(frozen=True)
class ExpirationFilterResult:
    eligible: tuple[TimedOptionQuote, ...]
    invalid_expiration_count: int
    unsupported_contract_count: int
    expired_count: int
    insufficient_remaining_time_count: int


def filter_chain_by_expiration(
    chain: OptionChain, *, now: datetime,
    minimum_remaining_seconds: float = 0.0,
    **filter_options,
) -> ExpirationFilterResult:
    """Apply strict model timing after ordinary quote filters.

    Calendar infrastructure failures propagate rather than masquerading as
    contract rejections. Counts describe contracts, not strategy pairs.
    """
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("Current time must include a timezone.")
    if (isinstance(minimum_remaining_seconds, bool)
            or not isinstance(minimum_remaining_seconds, (int, float))
            or not isfinite(minimum_remaining_seconds)
            or minimum_remaining_seconds < 0):
        raise ValueError("Invalid minimum remaining seconds.")
    if "reference_date" in filter_options:
        raise ValueError("Expiration filtering derives the exchange date from now.")
    quotes = filter_chain(chain, now=now, **filter_options)
    eligible = []
    invalid = unsupported = expired = insufficient = 0
    for quote in quotes:
        try:
            timing = resolve_expiration_timing(quote.contract, evaluated_at=now)
        except ProductPolicyError:
            unsupported += 1
            continue
        except ExpirationTimeError:
            invalid += 1
            continue
        if timing.expired:
            expired += 1
        elif timing.remaining_seconds < minimum_remaining_seconds:
            insufficient += 1
        else:
            eligible.append(TimedOptionQuote(quote, timing))
    return ExpirationFilterResult(tuple(eligible), invalid, unsupported, expired, insufficient)
