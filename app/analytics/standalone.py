"""Single-leg research economics. No execution or margin assumptions."""

from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite, log, sqrt
from typing import Literal

from scipy.special import ndtr

from app.analytics.expected_value import expected_call_intrinsic, expected_put_intrinsic
from app.analytics.ranking import RankingConfig, RankingProfile
from app.data.filters import TimedOptionQuote

SingleStrategy = Literal["long_call", "long_put", "short_call", "short_put"]


@dataclass(frozen=True)
class SingleLeg:
    strategy: SingleStrategy
    contract_symbol: str
    expiration: date
    strike: float
    quantity: int
    multiplier: int
    quote_timestamp: datetime
    remaining_seconds: float
    entry_price: float
    commission_cost: float
    breakeven: float
    net_probability_of_profit: float
    expected_net_pnl: float
    maximum_loss: float | None
    maximum_profit: float | None
    expected_return_on_risk: float | None
    worthless_probability: float | None = None
    max_profit_probability: float | None = None


def evaluate_leg(
    item: TimedOptionQuote, strategy: SingleStrategy, *, spot: float,
    quantity: int, commission: float, rate: float, dividend: float,
) -> SingleLeg:
    """Risk-neutral expiry distribution at executable-side displayed prices."""
    quote = item.quote
    contract = quote.contract
    short = strategy.startswith("short_")
    call = contract.option_type == "call"
    if strategy not in ("short_" + contract.option_type, "long_" + contract.option_type):
        raise ValueError("Strategy and contract disagree")
    price = quote.bid if short else quote.ask
    size = quote.bid_size if short else quote.ask_size
    sigma = quote.implied_volatility
    t = item.timing.time_to_expiry
    k = contract.strike
    if (type(quantity) is not int or not 0 < quantity <= size or not sigma
            or min(price, spot, k, sigma, t) <= 0 or commission < 0
            or not all(map(isfinite, (spot, price, k, sigma, rate, dividend, t, commission)))):
        raise ValueError("Invalid valuation inputs or insufficient displayed size")

    units = quantity * contract.multiplier
    costs = commission * quantity
    premium = price * units + (-costs if short else costs)
    threshold = k + (premium if call else -premium) / units
    if premium <= 0 or threshold <= 0 or not isfinite(threshold):
        raise ValueError("Nonpositive premium or infeasible breakeven")

    expected = (expected_call_intrinsic if call else expected_put_intrinsic)(
        spot=spot, strike=k, time_to_expiry=t, volatility=sigma,
        risk_free_rate=rate, dividend_yield=dividend,
    )
    if not isfinite(expected) or expected < 0:
        raise ValueError("Invalid modeled payoff")
    z = (log(spot / threshold) + (rate - dividend - sigma**2 / 2) * t) / (sigma * sqrt(t))
    pop = float(ndtr(z if call != short else -z))
    pnl = float((expected * units - premium) * (-1 if short else 1))
    put_bound = k * units - premium
    loss = (None if call else put_bound) if short else premium
    profit = premium if short else (None if call else put_bound)
    if any(x is not None and (not isfinite(x) or x <= 0) for x in (loss, profit)):
        raise ValueError("Inconsistent payoff bounds")
    ratio = pnl / loss if loss is not None else None
    if ((loss is not None and pnl < -loss - 1e-8)
            or (profit is not None and pnl > profit + 1e-8)):
        raise ValueError("Expected payoff outside attainable bounds")
    if not all(isfinite(x) for x in (pop, pnl, z, ratio or 0)):
        raise ValueError("Nonfinite standalone economics")
    strike_z = (log(spot/k) + (rate-dividend-sigma**2/2)*t) / (sigma*sqrt(t))
    worthless = float(ndtr(-strike_z if call else strike_z))
    return SingleLeg(
        strategy, contract.contract_symbol, contract.expiration, k, quantity,
        contract.multiplier, quote.quote_timestamp, item.timing.remaining_seconds,
        price, costs, threshold, pop, pnl, loss, profit, ratio,
        worthless, worthless if short else None,
    )


def rejection(leg: SingleLeg, policy: RankingConfig) -> str | None:
    if leg.maximum_loss is None:
        return "unbounded_loss"
    if leg.maximum_loss > policy.maximum_loss:
        return "maximum_loss"
    if leg.net_probability_of_profit < policy.minimum_probability_of_profit:
        return "probability"
    if not policy.research_mode:
        if leg.expected_net_pnl <= 0 or leg.expected_net_pnl < policy.minimum_expected_net_pnl:
            return "expected_pnl"
        if leg.expected_return_on_risk < policy.minimum_expected_return_on_risk:
            return "expected_return"
        if leg.strategy.startswith("short_") and leg.maximum_profit < policy.minimum_net_credit:
            return "net_credit"
    return None


def profile_key(leg, profile: RankingProfile):
    """Comparable metrics for a standalone leg or a spread."""
    metrics = {
        RankingProfile.HIGH_PROBABILITY_INCOME: leg.net_probability_of_profit,
        RankingProfile.BALANCED: leg.expected_return_on_risk,
        RankingProfile.MAXIMUM_EXPECTED_VALUE: leg.expected_net_pnl,
    }
    return (-metrics[profile], -leg.expected_net_pnl)


def sort_key(leg: SingleLeg, profile: RankingProfile):
    return (*profile_key(leg, profile), leg.contract_symbol, leg.strategy)
