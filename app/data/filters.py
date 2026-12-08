
from datetime import date, datetime, timezone

from app.market_time import exchange_date
from app.data.options import OptionChain, OptionQuote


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
