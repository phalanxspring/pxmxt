"""Permanent financial valuation numerical regression tests."""

from dataclasses import replace
from datetime import timedelta
from math import inf, isfinite, nan
from sys import float_info

import pytest

from app.analytics import pricing
from app.analytics.exceptions import FinancialNumericalError
from app.analytics.portfolio import (
    calculate_portfolio_greeks,
    _aggregate_greek_legs,
    _aggregate_gross_greek_legs,
)
from app.analytics.pricing import (
    black_scholes,
    implied_volatility,
    combine_greeks,
)
from app.analytics.stress import (
    _checked_stress_value,
    _checked_stress_sum,
)
from app.analytics.scenario_comparison import (
    compare_stress_scenarios,
)

from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
    build_portfolio_risk_report,
)
from tests.test_stress_intraday import run_stress
from tests.test_scenario_provenance import make_scenario


MAX_FLOAT = float_info.max

METRICS = (
    "price",
    "delta",
    "gamma",
    "theta",
    "vega",
    "rho",
)

GREEKS = METRICS[1:]


def pricing_inputs(option_type="call", **overrides):
    values = {
        "option_type": option_type,
        "spot": 100.0,
        "strike": 100.0,
        "time_to_expiry": 0.5,
        "volatility": 0.25,
        "risk_free_rate": 0.04,
        "dividend_yield": 0.01,
    }

    values.update(overrides)
    return values


def assert_finite_greeks(result, metrics=GREEKS):
    for metric in metrics:
        assert isfinite(getattr(result, metric)), metric


@pytest.mark.parametrize("option_type", ("call", "put"))
@pytest.mark.parametrize(
    "overrides",
    (
        {"spot": 1e308, "strike": 1e-308},
        {"spot": 1e-308, "strike": 1e308},
        {"volatility": 1e308},
        {"volatility": 5e-324, "time_to_expiry": 1e-300},
        {"risk_free_rate": -1e308},
        {"risk_free_rate": 1e308},
        {"dividend_yield": -1e308},
        {"dividend_yield": 1e308},
        {"spot": 1e308, "volatility": 10.0},
    ),
)
def test_black_scholes_numerical_boundaries(
    option_type, overrides
):
    with pytest.raises(FinancialNumericalError):
        black_scholes(
            **pricing_inputs(option_type, **overrides)
        )


@pytest.mark.parametrize("option_type", ("call", "put"))
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize("remaining_seconds", (0.000001, 1, 60, 1800))
def test_normal_fractional_pricing(
    option_type, dte, remaining_seconds
):
    result = black_scholes(
        **pricing_inputs(
            option_type,
            time_to_expiry=(
                dte * 86400 + remaining_seconds
            ) / (365 * 86400),
        )
    )

    assert_finite_greeks(result, METRICS)


@pytest.mark.parametrize("option_type", ("call", "put"))
@pytest.mark.parametrize(
    "field,value",
    (
        ("risk_free_rate", -1e308),
        ("risk_free_rate", 1e308),
        ("dividend_yield", -1e308),
        ("dividend_yield", 1e308),
    ),
)
def test_implied_volatility_discount_boundary(
    option_type, field, value
):
    inputs = pricing_inputs(option_type)
    inputs.pop("volatility")
    inputs[field] = value

    with pytest.raises(FinancialNumericalError):
        implied_volatility(
            market_price=10.0,
            **inputs,
        )


@pytest.mark.parametrize("option_type", ("call", "put"))
@pytest.mark.parametrize(
    "solver_result",
    (nan, inf, -inf, -1.0, 1e308),
)
def test_invalid_implied_volatility_solver_result(
    monkeypatch, option_type, solver_result
):
    inputs = pricing_inputs(option_type)
    price = black_scholes(**inputs).price
    inputs.pop("volatility")

    monkeypatch.setattr(
        pricing,
        "brentq",
        lambda *args, **kwargs: solver_result,
    )

    with pytest.raises(FinancialNumericalError):
        implied_volatility(
            market_price=price,
            **inputs,
        )


@pytest.mark.parametrize("option_type", ("call", "put"))
@pytest.mark.parametrize(
    "exception_type",
    (OverflowError, FloatingPointError, ZeroDivisionError),
)
def test_implied_volatility_solver_arithmetic(
    monkeypatch, option_type, exception_type
):
    inputs = pricing_inputs(option_type)
    price = black_scholes(**inputs).price
    inputs.pop("volatility")

    def fail(*args, **kwargs):
        raise exception_type("Injected arithmetic failure")

    monkeypatch.setattr(pricing, "brentq", fail)

    with pytest.raises(FinancialNumericalError) as caught:
        implied_volatility(
            market_price=price,
            **inputs,
        )

    assert isinstance(caught.value.__cause__, exception_type)


@pytest.mark.parametrize("option_type", ("call", "put"))
@pytest.mark.parametrize("volatility", (0.15, 0.25, 0.50, 1.0))
def test_normal_implied_volatility(option_type, volatility):
    inputs = pricing_inputs(
        option_type, volatility=volatility
    )

    price = black_scholes(**inputs).price
    inputs.pop("volatility")

    recovered = implied_volatility(
        market_price=price,
        **inputs,
    )

    assert recovered == pytest.approx(
        volatility, abs=1e-8
    )


@pytest.mark.parametrize("metric", METRICS)
@pytest.mark.parametrize("value", (nan, inf, -inf))
def test_combined_greeks_nonfinite_input(metric, value):
    result = black_scholes(**pricing_inputs())
    result = replace(result, **{metric: value})

    with pytest.raises(FinancialNumericalError):
        combine_greeks([(result, 1, 1)])


@pytest.mark.parametrize(
    "aggregate",
    (
        combine_greeks,
        _aggregate_greek_legs,
        _aggregate_gross_greek_legs,
    ),
)
@pytest.mark.parametrize("metric", GREEKS)
@pytest.mark.parametrize("direction", (-1, 1))
@pytest.mark.parametrize("failure", ("scaling", "sum"))
def test_greek_aggregation_overflow(
    aggregate, metric, direction, failure
):
    result = black_scholes(**pricing_inputs())
    result = replace(result, **{metric: MAX_FLOAT})

    if failure == "scaling":
        legs = [(result, direction, 2)]
    else:
        legs = [
            (result, direction, 1),
            (result, direction, 1),
        ]

    with pytest.raises(FinancialNumericalError):
        aggregate(legs)


@pytest.mark.parametrize("value", (nan, inf, -inf))
def test_stress_nonfinite_arithmetic(value):
    with pytest.raises(FinancialNumericalError):
        _checked_stress_value(
            lambda: value,
            "regression value",
        )


@pytest.mark.parametrize(
    "exception_type",
    (OverflowError, FloatingPointError, ZeroDivisionError),
)
def test_stress_arithmetic_exception(exception_type):
    def fail():
        raise exception_type("Injected arithmetic failure")

    with pytest.raises(FinancialNumericalError) as caught:
        _checked_stress_value(fail, "regression value")

    assert isinstance(caught.value.__cause__, exception_type)


@pytest.mark.parametrize("direction", (-1, 1))
def test_stress_cumulative_overflow(direction):
    with pytest.raises(FinancialNumericalError):
        _checked_stress_sum(
            (direction * MAX_FLOAT,) * 2,
            "regression sum",
        )


@pytest.mark.parametrize(
    "exception_type",
    (TypeError, KeyError, AttributeError, RuntimeError),
)
def test_stress_programming_errors_not_reclassified(
    exception_type,
):
    def fail():
        raise exception_type("Injected programming error")

    with pytest.raises(exception_type) as caught:
        _checked_stress_value(fail, "regression value")

    assert type(caught.value) is exception_type


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize(
    "overrides",
    (
        {"volatility": 1e308},
        {"risk_free_rate": -1e308},
        {"dividend_yield": -1e308},
    ),
)
def test_portfolio_numerical_failure(
    strategy, dte, overrides
):
    portfolio, data = make_portfolio(strategy)

    data = {
        key: {**values, **overrides}
        for key, values in data.items()
    }

    now = CUTOFF - timedelta(days=dte, minutes=30)

    with pytest.raises(FinancialNumericalError):
        calculate_portfolio_greeks(
            portfolio,
            market_data=data,
            evaluated_at=now,
        )


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize("interface", ("single", "multi"))
@pytest.mark.parametrize(
    "overrides",
    (
        {"volatility": 1e308},
        {"risk_free_rate": -1e308},
        {"dividend_yield": -1e308},
    ),
)
def test_stress_numerical_failure(
    strategy, dte, interface, overrides
):
    portfolio, data = make_portfolio(strategy)

    data = {
        key: {**values, **overrides}
        for key, values in data.items()
    }

    now = CUTOFF - timedelta(days=dte, minutes=30)

    with pytest.raises(FinancialNumericalError):
        run_stress(
            interface,
            portfolio,
            data,
            evaluated_at=now,
            seconds=60,
        )


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize("interface", ("single", "multi"))
def test_normal_integrated_financial_valuation(
    strategy, dte, interface
):
    portfolio, data = make_portfolio(strategy)

    now = CUTOFF - timedelta(days=dte, minutes=30)

    scenarios = (
        make_scenario("before", interface, 60),
        make_scenario(
            "expiration",
            interface,
            (CUTOFF - now).total_seconds(),
        ),
    )

    report = build_portfolio_risk_report(
        portfolio,
        market_data=data,
        limits=permissive_limits(),
        stress_scenarios=scenarios,
        evaluated_at=now,
    )

    assert report.evaluated_at == now
    assert report.has_complete_check_coverage

    assert_finite_greeks(report.portfolio_greeks)

    comparison = report.scenario_comparison

    assert comparison.scenario_count == 2
    assert comparison.scenarios_with_expiration_crossings == 1

    for entry in comparison.comparisons:
        assert isfinite(entry.current_value)
        assert isfinite(entry.stressed_value)
        assert isfinite(entry.pnl_change)

        if entry.pnl_pct_of_current_value is not None:
            assert isfinite(entry.pnl_pct_of_current_value)


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize("interface", ("single", "multi"))
def test_scenario_comparison_propagates_numerical_failure(
    strategy, dte, interface
):
    portfolio, data = make_portfolio(strategy)

    data = {
        key: {**values, "volatility": 1e308}
        for key, values in data.items()
    }

    now = CUTOFF - timedelta(days=dte, minutes=30)

    with pytest.raises(FinancialNumericalError):
        compare_stress_scenarios(
            portfolio,
            market_data=data,
            scenarios=(
                make_scenario("numerical", interface, 60),
            ),
            evaluated_at=now,
        )
