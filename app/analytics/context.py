"""Point-in-time research context from normalized, independently supplied evidence."""

from datetime import date, datetime, timedelta
from math import isfinite, log, sqrt
from statistics import correlation, fmean, median, stdev
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.data.filters import bid_ask_spread_pct, filter_chain_by_expiration
from app.data.market import HistoricalPriceBar
from app.data.options import OptionChain
from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import exchange_date
from app.monitoring.time import normalize_utc_timestamp
from app.services.opportunity_input import prepare_opportunity_input


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Event(Evidence):
    kind: Literal["earnings", "economic"]
    symbol: str | None = None
    name: str = Field(min_length=1, max_length=100)
    announced_at: datetime
    occurs_at: datetime

    @field_validator("announced_at", "occurs_at")
    @classmethod
    def utc(cls, value):
        return normalize_utc_timestamp(value)


class VolatilitySample(Evidence):
    symbol: str
    observed_at: datetime
    calendar_dte: int = Field(ge=0)
    atm_iv: float = Field(gt=0)


class Term(Evidence):
    expiration: date
    calendar_dte: int
    atm_iv: float
    put_minus_call_skew: float | None
    median_spread_pct: float | None
    contracts: int


class MarketContext(Evidence):
    symbol: str
    as_of: datetime
    last_close_at: datetime
    regime: Literal["uptrend", "downtrend", "range"]
    sma20: float
    return_20_sessions: float
    annualized_realized_volatility: float
    benchmark_correlation: float | None
    terms: tuple[Term, ...]
    iv_rank: float | None
    iv_percentile: float | None
    comparable_iv_samples: int
    events: tuple[Event, ...] | None


def _closed_bars(bars, at):
    if not 21 <= len(bars) <= 500:
        raise ValueError("Expected 21 to 500 completed daily bars")
    previous = None
    for bar in bars:
        stamp = normalize_utc_timestamp(bar.timestamp)
        day = exchange_date(stamp)
        session = get_market_session(MarketCalendar.NYSE, day)
        if (not session or stamp != session.market_close or stamp > at
                or not isfinite(bar.close) or bar.close <= 0):
            raise ValueError("Invalid or incomplete daily close")
        if previous:
            gap = (day - previous).days
            if not 1 <= gap <= 10 or any(
                get_market_session(MarketCalendar.NYSE, previous + timedelta(days=n))
                for n in range(1, gap)
            ):
                raise ValueError("Missing, duplicate or unordered trading session")
        previous = day
    if (exchange_date(at) - previous).days > 10:
        raise ValueError("Stale daily bars")
    for n in range(1, (exchange_date(at) - previous).days + 1):
        session = get_market_session(MarketCalendar.NYSE, previous + timedelta(days=n))
        if session and session.market_close <= at:
            raise ValueError("Missing latest completed session")
    prices = [bar.close for bar in bars[-21:]]
    return [log(b) - log(a) for a, b in zip(prices, prices[1:])]


def _terms(chain, at):
    if len(chain.contracts) > 1000:
        raise ValueError("Chain exceeds research budget")
    prepared = prepare_opportunity_input(chain, evaluated_at=at)
    spot = prepared.chain.underlying_price
    timed = filter_chain_by_expiration(
        prepared.chain, now=at, min_dte=0, max_dte=365,
        min_volume=0, min_open_interest=0, max_spread_pct=100,
    )
    buckets = {}
    for item in timed.eligible:
        q = item.quote
        if q.implied_volatility and isfinite(q.implied_volatility):
            buckets.setdefault(q.contract.expiration, []).append(q)
    for expiry, quotes in sorted(buckets.items()):
        def nearest(selected):
            if not selected:
                return None
            distance = min(abs(q.contract.strike - spot) for q in selected)
            return fmean(q.implied_volatility for q in selected
                         if abs(q.contract.strike - spot) == distance)
        put = nearest([q for q in quotes if q.contract.option_type == "put"
                       and q.contract.strike < spot])
        call = nearest([q for q in quotes if q.contract.option_type == "call"
                        and q.contract.strike > spot])
        spreads = [bid_ask_spread_pct(q) for q in quotes]
        yield Term(
            expiration=expiry, calendar_dte=(expiry - exchange_date(at)).days,
            atm_iv=nearest(quotes), contracts=len(quotes),
            put_minus_call_skew=put - call if put is not None and call is not None else None,
            median_spread_pct=median(spreads),
        )


def market_context(chain: OptionChain, bars: list[HistoricalPriceBar], *, at: datetime,
                   benchmark=None, iv_history=(), events=None) -> MarketContext:
    """Daily closes must already be normalized to the scheduled exchange close."""
    at = normalize_utc_timestamp(at)
    if len(iv_history) > 5000 or (events is not None and len(events) > 1000):
        raise ValueError("Context input budget exceeded")
    returns = _closed_bars(bars, at)
    vol = stdev(returns) * sqrt(252)
    change = bars[-1].close / bars[-21].close - 1
    band = vol * sqrt(20 / 252)
    regime = "uptrend" if change > band else "downtrend" if change < -band else "range"
    corr = None
    if benchmark is not None:
        other = _closed_bars(benchmark, at)
        if [b.timestamp for b in bars[-21:]] != [b.timestamp for b in benchmark[-21:]]:
            raise ValueError("Misaligned benchmark")
        if vol and stdev(other):
            corr = correlation(returns, other)

    terms = tuple(_terms(chain, at))
    history = {}
    for sample in iv_history:
        stamp = normalize_utc_timestamp(sample.observed_at)
        if stamp >= at or sample.symbol != chain.underlying_symbol:
            raise ValueError("Invalid historical IV provenance")
        if terms and sample.calendar_dte == terms[0].calendar_dte:
            day = exchange_date(stamp)
            if day >= exchange_date(at) or day in history:
                raise ValueError("Expected one IV sample per prior session")
            history[day] = sample.atm_iv
    rank = percentile = None
    if len(history) >= 20:
        values = list(history.values())
        iv = terms[0].atm_iv
        low, high = min(values), max(values)
        if high > low:
            rank = max(0.0, min(1.0, (iv - low) / (high - low)))
        percentile = fmean(x <= iv for x in values)
    upcoming = None
    if events is not None:
        upcoming = tuple(sorted((
            e for e in events if e.announced_at <= at <= e.occurs_at <= at + timedelta(days=7)
            and (e.symbol == chain.underlying_symbol or (e.kind == "economic" and e.symbol is None))
        ), key=lambda e: e.occurs_at))
    return MarketContext(
        symbol=chain.underlying_symbol, as_of=at,
        last_close_at=normalize_utc_timestamp(bars[-1].timestamp),
        regime=regime, sma20=fmean(b.close for b in bars[-20:]),
        return_20_sessions=change, annualized_realized_volatility=vol,
        benchmark_correlation=corr, terms=terms, iv_rank=rank,
        iv_percentile=percentile, comparable_iv_samples=len(history), events=upcoming,
    )
