"""Fixed-cost expiration economics for vertical option spreads."""
from dataclasses import dataclass
from math import isfinite
from numbers import Real

from app.analytics.spreads import SpreadAnalysis


@dataclass(frozen=True)
class SpreadEconomics:
    gross_max_profit: float
    gross_max_loss: float
    gross_breakeven: float
    commission_cost: float
    additional_cost: float
    total_cost: float
    cost_per_share: float
    net_max_profit: float
    net_max_loss: float
    net_breakeven: float | None
    net_return_on_risk: float
    positive_profit_possible: bool


def _number(value, name):
    if type(value) is float:
        if isfinite(value):
            return value
        raise ValueError(f"{name} must be a finite real number.")
    if type(value) is int:
        if isfinite(value):
            return float(value)
        raise ValueError(f"{name} must be a finite real number.")
    if isinstance(value, bool) or not isinstance(value, Real) or not isfinite(value):
        raise ValueError(f"{name} must be a finite real number.")
    return float(value)


def calculate_spread_economics(
    analysis: SpreadAnalysis,
    *,
    commission_per_contract_per_leg: float = 0.0,
    round_trip: bool = False,
    additional_cost: float = 0.0,
) -> SpreadEconomics:
    """Apply fixed position-level costs to a validated spread analysis.

    Round-trip commissions are a cost scenario, not an early-exit model.
    Additional cost is a total position-level amount, not a per-leg fee.
    """
    if not isinstance(analysis, SpreadAnalysis):
        raise ValueError("A SpreadAnalysis is required.")
    if type(round_trip) is not bool:
        raise ValueError("round_trip must be boolean.")
    commission = _number(commission_per_contract_per_leg, "commission")
    extra = _number(additional_cost, "additional_cost")
    if commission < 0 or extra < 0:
        raise ValueError("Costs cannot be negative.")
    for value in (analysis.quantity, analysis.multiplier):
        if type(value) is not int or value <= 0:
            raise ValueError("Quantity and multiplier must be positive integers.")
    profit = _number(analysis.max_profit, "max_profit")
    loss = _number(analysis.max_loss, "max_loss")
    breakeven = _number(analysis.breakeven, "breakeven")
    if min(profit, loss, breakeven) <= 0:
        raise ValueError("Gross profit, loss and breakeven must be positive.")
    directions = {"bull_put": 1, "bull_call": 1, "bear_call": -1, "bear_put": -1}
    if analysis.strategy not in directions:
        raise ValueError("Unsupported spread strategy.")
    commission_cost = commission * analysis.quantity * 2 * (2 if round_trip else 1)
    total = commission_cost + extra
    per_share = total / (analysis.quantity * analysis.multiplier)
    net_profit = profit - total
    net_loss = loss + total
    possible = net_profit > 0
    net_be = breakeven + directions[analysis.strategy] * per_share if possible else None
    ratio = net_profit / net_loss
    if not all(isfinite(v) for v in (commission_cost, total, per_share, net_profit, net_loss, ratio)):
        raise ValueError("Nonfinite economic result.")
    if net_be is not None and (not isfinite(net_be) or net_be <= 0):
        raise ValueError("Invalid net breakeven.")
    return SpreadEconomics(profit, loss, breakeven, commission_cost, extra,
                           total, per_share, net_profit, net_loss, net_be, ratio, possible)


def validate_opportunity_economics(opportunity) -> None:
    """Validate shared economic fields on domain and response objects.

    This checks accounting consistency, not the accuracy of a market forecast.
    Raises ValueError for inconsistent or missing economic data.
    """
    from math import isclose

    def equal(actual, expected, name):
        actual = _number(actual, name)
        expected = _number(expected, name)
        if not isclose(actual, expected, rel_tol=1e-10, abs_tol=1e-8):
            raise ValueError(f"Inconsistent {name}.")

    a = opportunity.analysis
    e = opportunity.economics
    if e is None or opportunity.net_probability_of_profit is None:
        raise ValueError("Missing opportunity economics.")
    if opportunity.strategy != a.strategy:
        raise ValueError("Inconsistent strategy.")
    for value in (a.quantity, a.multiplier):
        if type(value) is not int or value <= 0:
            raise ValueError("Invalid position size.")
    for name in ("max_profit", "max_loss", "breakeven"):
        if _number(getattr(a, name), name) <= 0:
            raise ValueError(f"Invalid {name}.")
        equal(getattr(e, "gross_" + name), getattr(a, name), "gross_" + name)
    for name in ("commission_cost", "additional_cost", "total_cost", "cost_per_share"):
        if _number(getattr(e, name), name) < 0:
            raise ValueError(f"Negative {name}.")
    equal(opportunity.commission_cost, e.commission_cost, "commission_cost")
    equal(e.total_cost, e.commission_cost + e.additional_cost, "total_cost")
    equal(e.cost_per_share, e.total_cost / (a.quantity * a.multiplier), "cost_per_share")
    equal(e.net_max_profit, a.max_profit - e.total_cost, "net_max_profit")
    equal(e.net_max_loss, a.max_loss + e.total_cost, "net_max_loss")
    if e.net_max_loss <= 0:
        raise ValueError("Invalid net maximum loss.")
    equal(e.net_return_on_risk, e.net_max_profit / e.net_max_loss, "net_return_on_risk")
    possible = e.net_max_profit > 0
    if type(e.positive_profit_possible) is not bool or e.positive_profit_possible != possible:
        raise ValueError("Inconsistent positive_profit_possible.")
    directions = {"bull_put": 1, "bull_call": 1, "bear_call": -1, "bear_put": -1}
    if a.strategy not in directions:
        raise ValueError("Unsupported strategy.")
    if possible:
        equal(e.net_breakeven, a.breakeven + directions[a.strategy] * e.cost_per_share, "net_breakeven")
        if e.net_breakeven <= 0:
            raise ValueError("Invalid net breakeven.")
    elif e.net_breakeven is not None:
        raise ValueError("Breakeven exists without positive profit.")
    gross = _number(opportunity.expected_gross_pnl, "expected_gross_pnl")
    net = _number(opportunity.expected_net_pnl, "expected_net_pnl")
    equal(net, gross - e.total_cost, "expected_net_pnl")
    equal(opportunity.expected_return_on_risk, net / e.net_max_loss, "expected_return_on_risk")
    for value, lower, upper in ((gross, -a.max_loss, a.max_profit), (net, -e.net_max_loss, e.net_max_profit)):
        if ((value < lower and not isclose(value, lower, rel_tol=1e-10, abs_tol=1e-8)) or
                (value > upper and not isclose(value, upper, rel_tol=1e-10, abs_tol=1e-8))):
            raise ValueError("Expected P&L outside expiration payoff bounds.")
    gross_pop = _number(opportunity.probability_of_profit, "probability_of_profit")
    net_pop = _number(opportunity.net_probability_of_profit, "net_probability_of_profit")
    if not 0 <= net_pop <= 1 or not 0 <= gross_pop <= 1:
        raise ValueError("Invalid probability.")
    if net_pop > gross_pop + 1e-12 or (not possible and net_pop != 0):
        raise ValueError("Inconsistent net probability.")
    if e.total_cost == 0:
        equal(net_pop, gross_pop, "zero-cost probability")
