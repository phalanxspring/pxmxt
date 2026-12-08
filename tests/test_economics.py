from dataclasses import replace

import pytest

from app.analytics.economics import calculate_spread_economics
from app.analytics.spreads import analyze_spread


def analysis(strategy="bull_put", quantity=1, multiplier=100):
    bullish = strategy.startswith("bull")
    credit = strategy in ("bull_put", "bear_call")
    long_strike, short_strike = (95., 100.) if bullish else (100., 95.)
    long_premium, short_premium = (1., 1.5) if credit else (1.5, 1.)
    return analyze_spread(strategy, long_strike, short_strike,
                          long_premium, short_premium, quantity, multiplier)


@pytest.mark.parametrize("strategy", ["bull_put", "bull_call", "bear_call", "bear_put"])
def test_zero_cost_parity(strategy):
    a = analysis(strategy)
    e = calculate_spread_economics(a)
    assert e.net_max_profit == a.max_profit
    assert e.net_max_loss == a.max_loss
    assert e.net_breakeven == a.breakeven
    assert e.net_return_on_risk == a.risk_reward_ratio
    assert e.positive_profit_possible


@pytest.mark.parametrize("strategy,direction", [("bull_put",1),("bull_call",1),("bear_call",-1),("bear_put",-1)])
@pytest.mark.parametrize("round_trip", [False, True])
@pytest.mark.parametrize("quantity,multiplier", [(1,100),(3,100),(2,50)])
def test_cost_adjustments(strategy, direction, round_trip, quantity, multiplier):
    a = analysis(strategy, quantity, multiplier)
    e = calculate_spread_economics(a, commission_per_contract_per_leg=.65, round_trip=round_trip, additional_cost=.25)
    commission = .65 * quantity * 2 * (2 if round_trip else 1)
    total = commission + .25
    assert e.commission_cost == pytest.approx(commission)
    assert e.total_cost == pytest.approx(total)
    assert e.cost_per_share == pytest.approx(total/(quantity*multiplier))
    assert e.net_max_profit == pytest.approx(a.max_profit-total)
    assert e.net_max_loss == pytest.approx(a.max_loss+total)
    assert e.net_breakeven == pytest.approx(a.breakeven+direction*total/(quantity*multiplier))
    assert e.net_return_on_risk == pytest.approx(e.net_max_profit/e.net_max_loss)


@pytest.mark.parametrize("cost", [50., 51.])
def test_no_positive_profit(cost):
    e = calculate_spread_economics(analysis(), additional_cost=cost)
    assert not e.positive_profit_possible
    assert e.net_breakeven is None
    assert e.net_max_profit <= 0


@pytest.mark.parametrize("field", ["commission_per_contract_per_leg", "additional_cost"])
@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), True, "1", None])
def test_invalid_cost(field, value):
    with pytest.raises(ValueError):
        calculate_spread_economics(analysis(), **{field:value})


@pytest.mark.parametrize("field,value", [("quantity",0),("quantity",True),("multiplier",0),("max_loss",0),("max_profit",float("nan")),("breakeven",0),("strategy","unknown")])
def test_invalid_analysis(field,value):
    with pytest.raises(ValueError):
        calculate_spread_economics(replace(analysis(), **{field:value}))


def test_invalid_round_trip():
    with pytest.raises(ValueError):
        calculate_spread_economics(analysis(), round_trip=1)


def test_invalid_type():
    with pytest.raises(ValueError):
        calculate_spread_economics(None)
