from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.analytics.economics import calculate_spread_economics, validate_opportunity_economics
from app.analytics.spreads import analyze_spread


def candidate(strategy="bull_put", fee=.65):
    credit = strategy in ("bull_put", "bear_call")
    a = analyze_spread(
        strategy=strategy,
        long_strike=95 if strategy in ("bull_put", "bull_call") else 105,
        short_strike=100,
        long_premium=1 if credit else 5,
        short_premium=2 if credit else 1,
    )
    e = calculate_spread_economics(a, commission_per_contract_per_leg=fee)
    gross = 10.
    net = gross - e.total_cost
    return SimpleNamespace(strategy=strategy, analysis=a, economics=e,
        commission_cost=e.commission_cost, expected_gross_pnl=gross,
        expected_net_pnl=net, expected_return_on_risk=net/e.net_max_loss,
        probability_of_profit=.8, net_probability_of_profit=.8 if fee == 0 else (.79 if e.positive_profit_possible else 0.))


@pytest.mark.parametrize("strategy", ["bull_put", "bear_call", "bull_call", "bear_put"])
@pytest.mark.parametrize("fee", [0., .65, 50., 60.])
def test_consistent_economics(strategy, fee):
    validate_opportunity_economics(candidate(strategy, fee))


@pytest.mark.parametrize("field,value", [
    ("gross_max_profit", 101.), ("gross_max_loss", 401.), ("gross_breakeven", 98.),
    ("commission_cost", 2.), ("additional_cost", -1.), ("total_cost", 2.),
    ("cost_per_share", .5), ("net_max_profit", 99.), ("net_max_loss", 400.),
    ("net_breakeven", None), ("net_return_on_risk", .9),
    ("positive_profit_possible", False), ("net_max_profit", float("nan")),
])
def test_reject_inconsistent_economics(field, value):
    c = candidate()
    c.economics = replace(c.economics, **{field: value})
    with pytest.raises(ValueError):
        validate_opportunity_economics(c)


@pytest.mark.parametrize("field,value", [
    ("economics", None), ("net_probability_of_profit", None),
    ("net_probability_of_profit", .9), ("probability_of_profit", float("inf")),
    ("expected_net_pnl", 9.), ("expected_return_on_risk", .1),
    ("commission_cost", 0.), ("strategy", "bear_call"),
])
def test_reject_inconsistent_opportunity(field, value):
    c = candidate()
    setattr(c, field, value)
    with pytest.raises(ValueError):
        validate_opportunity_economics(c)


@pytest.mark.parametrize("gross", [-401., 101.])
def test_reject_expected_payoff_outside_bounds(gross):
    c = candidate()
    c.expected_gross_pnl = gross
    c.expected_net_pnl = gross - c.economics.total_cost
    c.expected_return_on_risk = c.expected_net_pnl / c.economics.net_max_loss
    with pytest.raises(ValueError, match="payoff bounds"):
        validate_opportunity_economics(c)


def test_zero_cost_probability_parity():
    c = candidate(fee=0.)
    c.net_probability_of_profit = .7
    with pytest.raises(ValueError):
        validate_opportunity_economics(c)
