"""Offline quote-to-quote research with point-in-time evidence and explicit exclusions."""

from collections import Counter
from datetime import datetime, timedelta
from math import isfinite
from statistics import fmean
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.analytics.spreads import STRATEGIES, Strategy
from app.analytics.standalone import SingleStrategy
from app.data.options import OptionChain
from app.expiration_time import resolve_expiration_timing
from app.market_calendar import MarketCalendar, is_market_open
from app.monitoring.time import normalize_utc_timestamp
from app.services.opportunity_input import prepare_opportunity_input
from app.services.opportunity_quality import OpportunityMarketDataQualityError


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Costs(Inputs):
    fee_per_contract_per_side: float = Field(ge=0, le=100, strict=True)
    slippage_per_share_per_side: float = Field(ge=0, le=100, strict=True)


class Forecast(Inputs):
    """Frozen forecast for a specified exit horizon, never an inferred settlement."""

    strategy: SingleStrategy | Strategy
    long_symbol: str | None = None
    short_symbol: str | None = None
    quantity: int = Field(ge=1, le=100, strict=True)
    entry: datetime
    exit: datetime
    pop: float = Field(ge=0, le=1)
    expected_net_pnl: float
    regime: str = Field(min_length=1, max_length=40)

    @field_validator("entry", "exit")
    @classmethod
    def utc(cls, value):
        return normalize_utc_timestamp(value)

    @model_validator(mode="after")
    def validate_trade(self):
        if normalize_utc_timestamp(self.exit) <= normalize_utc_timestamp(self.entry):
            raise ValueError("Invalid forecast horizon")
        sides = (bool(self.long_symbol), bool(self.short_symbol))
        expected = (not self.strategy.startswith("short_"), not self.strategy.startswith("long_"))
        if sides != expected or self.long_symbol == self.short_symbol:
            raise ValueError("Trade legs disagree with strategy")
        return self


class Outcome(Inputs):
    forecast: Forecast
    pnl: float | None
    excluded: Literal["invalid_chain", "missing_chain", "missing_leg", "changed_terms", "illiquid",
                      "outside_session", "assignment_risk", "expired", "invalid_trade"] | None

    @model_validator(mode="after")
    def consistent(self):
        if (self.pnl is None) != (self.excluded is not None):
            raise ValueError("Each trial requires one outcome or exclusion")
        return self


def replay(trade: Forecast, opening: OptionChain | None, closing: OptionChain | None,
           costs: Costs) -> Outcome:
    """Charge both sides. Exclude early assignment exposure instead of guessing fills."""
    def skip(reason):
        return Outcome(forecast=trade, pnl=None, excluded=reason)

    if opening is None or closing is None:
        return skip("missing_chain")
    if opening.underlying_symbol != closing.underlying_symbol:
        return skip("changed_terms")
    books = []
    for chain, at in ((opening, trade.entry), (closing, trade.exit)):
        if not is_market_open(MarketCalendar.NYSE, at):
            return skip("outside_session")
        if chain.as_of > at or any(q.quote_timestamp > at for q in chain.contracts):
            raise ValueError("Future data in replay")
        if any(obs.observed_at > at for obs in chain.underlying_observations):
            raise ValueError("Future underlying data")
        try:
            prepared = prepare_opportunity_input(chain, evaluated_at=at)
        except OpportunityMarketDataQualityError:
            return skip("invalid_chain")
        quotes = {q.contract.contract_symbol: q for q in prepared.chain.contracts}
        if len(quotes) != len(prepared.chain.contracts):
            raise ValueError("Ambiguous contract identity")
        books.append((quotes, prepared.chain.underlying_price))

    pnl = 0.0
    contracts = []
    for symbol, sign in ((trade.long_symbol, 1), (trade.short_symbol, -1)):
        if symbol is None:
            continue
        first, last = (book.get(symbol) for book, _ in books)
        if first is None or last is None:
            return skip("missing_leg")
        contract = first.contract
        if contract != last.contract:
            return skip("changed_terms")
        if not trade.strategy.endswith("_" + contract.option_type):
            return skip("invalid_trade")
        if resolve_expiration_timing(contract, evaluated_at=trade.exit).expired:
            return skip("expired")
        contracts.append(contract)
        buy, sell = (first, last) if sign == 1 else (last, first)
        if (min(buy.ask_size, sell.bid_size) < trade.quantity
                or sell.bid <= costs.slippage_per_share_per_side or buy.ask <= 0):
            return skip("illiquid")
        if sign == -1:
            direction = 1 if contract.option_type == "call" else -1
            if any(direction * (spot - contract.strike) > 0 for _, spot in books):
                return skip("assignment_risk")
        pnl += trade.quantity * (
            contract.multiplier * (sell.bid - buy.ask - 2 * costs.slippage_per_share_per_side)
            - 2 * costs.fee_per_contract_per_side
        )
    if len(contracts) == 2:
        long, short = contracts
        lower = STRATEGIES[trade.strategy]["strike_order"] == "long_lower"
        if (long.expiration != short.expiration or long.strike == short.strike
                or (long.strike < short.strike) != lower):
            return skip("invalid_trade")
    if not isfinite(pnl):
        raise ValueError("Invalid P&L")
    return Outcome(forecast=trade, pnl=pnl, excluded=None)


def summarize(trials: list[Outcome]) -> dict:
    """Equal weight per completed trial. No annualization or inferred account returns."""
    closed = sorted((x for x in trials if x.pnl is not None), key=lambda x: x.forecast.exit)
    summary = dict(trials=len(trials), completed=len(closed),
                   exclusions=dict(Counter(x.excluded for x in trials if x.excluded)))
    if not closed:
        return summary
    realized = [x.pnl for x in closed]
    equity = high = drawdown = 0.0
    for pnl in realized:
        equity += pnl
        high = max(high, equity)
        drawdown = max(drawdown, high - equity)
    tail = sorted(realized)[:(len(realized) + 19) // 20]
    summary.update(
        realized_net=equity, closed_trade_drawdown=drawdown,
        worst_five_percent_mean=fmean(tail),
        win_rate=fmean(x > 0 for x in realized),
        mean_predicted_pop=fmean(x.forecast.pop for x in closed),
        brier=fmean((x.forecast.pop - (x.pnl > 0)) ** 2 for x in closed),
        mean_ev_error=fmean(x.pnl - x.forecast.expected_net_pnl for x in closed),
    )
    if any(isinstance(v, float) and not isfinite(v) for v in summary.values()):
        raise ValueError("Invalid aggregate")
    return summary


def walk_forward(trials: list[Outcome], *, first_test: datetime, window: timedelta,
                 folds: int) -> list[dict]:
    """Expanding training samples with purged overlapping outcomes."""
    start = normalize_utc_timestamp(first_test)
    if type(folds) is not int or not 1 <= folds <= 100 or window <= timedelta(0):
        raise ValueError("Invalid window")
    if len(trials) > 10000:
        raise ValueError("Replay budget exceeded")
    results = []
    for _ in range(folds):
        end = start + window
        train = [x for x in trials if x.forecast.exit < start]
        test = [x for x in trials if start <= x.forecast.entry < end]
        complete = [x for x in test if x.forecast.exit < end]
        groups = {}
        for item in complete:
            groups.setdefault(item.forecast.regime, []).append(item)
        results.append(dict(
            start=start.isoformat(), end=end.isoformat(), train=summarize(train),
            test=summarize(complete), censored=len(test) - len(complete),
            regimes={key: summarize(group) for key, group in groups.items()},
        ))
        start = end
    return results
