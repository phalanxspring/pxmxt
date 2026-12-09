"""Permanent static risk numerical integrity regression tests."""

from dataclasses import replace
from datetime import timedelta
from math import isfinite

import pytest

from app.analytics.exceptions import FinancialNumericalError
from app.analytics.numerical import checked_sum, checked_value
from app.analytics.portfolio import Portfolio
from app.analytics.risk import (
    assess_position_risk,
    assess_portfolio_risk,
)
from app.analytics.concentration import (
    analyze_portfolio_concentration,
)
from app.analytics.portfolio_risk_report import (
    build_portfolio_risk_report,
)
from app.analytics.spreads import analyze_spread
from app.analytics.stress import _checked_stress_sum

from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
)


DEFINED_STRATEGIES = tuple(
    strategy
    for strategy in STRATEGIES
    if strategy != "short_call"
)

EXPECTED_RISK = {
    "long_call": (200.0, 200.0),
    "long_put": (200.0, 200.0),
    "short_put": (19800.0, 20000.0),
    "bull_put": (800.0, 800.0),
    "bear_call": (800.0, 800.0),
    "bull_call": (200.0, 200.0),
    "bear_put": (200.0, 200.0),
}


def evaluation_time(dte):
    return (
        CUTOFF
        - timedelta(days=dte)
        - timedelta(minutes=1)
    )


def make_extreme_book(strategy, quantity):
    portfolio, data = make_portfolio(strategy)
    position = portfolio.positions[0]

    position = replace(
        position,
        legs=tuple(
            replace(leg, quantity=quantity)
            for leg in position.legs
        ),
    )

    return Portfolio(positions=(position,)), data


@pytest.mark.parametrize("strategy", DEFINED_STRATEGIES)
@pytest.mark.parametrize("dte", range(8))
def test_normal_static_risk_and_fractional_report(strategy, dte):
    portfolio, data = make_portfolio(strategy)

    expected_loss, expected_buying_power = EXPECTED_RISK[strategy]

    position_risk = assess_position_risk(
        portfolio.positions[0]
    )

    assert position_risk.risk_status == "defined"
    assert position_risk.max_loss == expected_loss
    assert position_risk.capital_at_risk == expected_loss
    assert position_risk.buying_power_requirement == expected_buying_power

    risk = assess_portfolio_risk(portfolio)

    assert risk.total_max_loss == expected_loss
    assert risk.total_capital_at_risk == expected_loss
    assert risk.total_buying_power_requirement == expected_buying_power

    concentration = analyze_portfolio_concentration(portfolio)

    assert concentration.defined_risk_total == expected_loss
    assert concentration.risk_distribution_complete
    assert concentration.position_concentrations[0].share_of_defined_risk_pct == 100.0
    assert concentration.underlying_concentrations[0].share_of_defined_risk_pct == 100.0

    timestamp = evaluation_time(dte)

    report = build_portfolio_risk_report(
        portfolio,
        market_data=data,
        limits=permissive_limits(),
        evaluated_at=timestamp,
    )

    assert report.evaluated_at == timestamp
    assert report.portfolio_risk == risk
    assert report.concentration.defined_risk_total == expected_loss
    assert report.has_complete_check_coverage

    for check in report.checks:
        if check.observed is not None:
            assert isfinite(check.observed)


@pytest.mark.parametrize("strategy", DEFINED_STRATEGIES)
@pytest.mark.parametrize("quantity", [10**308, 10**400])
@pytest.mark.parametrize(
    "interface",
    ["position", "portfolio", "concentration"],
)
def test_static_risk_overflow(strategy, quantity, interface):
    portfolio, _ = make_extreme_book(strategy, quantity)

    with pytest.raises(FinancialNumericalError):
        if interface == "position":
            assess_position_risk(portfolio.positions[0])
        elif interface == "portfolio":
            assess_portfolio_risk(portfolio)
        else:
            analyze_portfolio_concentration(portfolio)


@pytest.mark.parametrize("strategy", DEFINED_STRATEGIES)
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize("quantity", [10**308, 10**400])
def test_integrated_static_risk_overflow(strategy, dte, quantity):
    portfolio, data = make_extreme_book(strategy, quantity)

    with pytest.raises(FinancialNumericalError):
        build_portfolio_risk_report(
            portfolio,
            market_data=data,
            limits=permissive_limits(),
            evaluated_at=evaluation_time(dte),
        )


@pytest.mark.parametrize("quantity", [1, 2, 10**308, 10**400])
def test_structural_unlimited_risk_is_not_numerical_failure(quantity):
    portfolio, _ = make_extreme_book("short_call", quantity)

    risk = assess_position_risk(portfolio.positions[0])

    assert risk.risk_status == "unlimited"
    assert risk.max_loss is None
    assert risk.capital_at_risk is None
    assert risk.buying_power_requirement is None

    aggregate = assess_portfolio_risk(portfolio)

    assert aggregate.unlimited_risk_positions == 1
    assert aggregate.total_max_loss is None
    assert aggregate.total_capital_at_risk is None
    assert aggregate.total_buying_power_requirement is None

    concentration = analyze_portfolio_concentration(portfolio)

    assert concentration.defined_risk_total == 0.0
    assert concentration.unquantified_position_count == 1
    assert not concentration.risk_distribution_complete
    assert concentration.position_concentrations[0].share_of_defined_risk_pct is None


def make_overflowing_aggregate(*, include_unlimited=False):
    portfolio, data = make_portfolio("long_call")
    position = portfolio.positions[0]

    large = replace(
        position,
        legs=tuple(
            replace(
                leg,
                entry_price=1e306,
                quantity=1,
            )
            for leg in position.legs
        ),
    )

    positions = (
        replace(large, position_id="LARGE-1"),
        replace(large, position_id="LARGE-2"),
    )

    if include_unlimited:
        short_book, short_data = make_portfolio("short_call")

        positions += (
            replace(
                short_book.positions[0],
                position_id="UNLIMITED",
            ),
        )

        data = {**data, **short_data}

    return Portfolio(positions=positions), data


@pytest.mark.parametrize(
    "interface",
    ["portfolio", "concentration", "report"],
)
def test_finite_positions_with_overflowing_aggregate(interface):
    portfolio, data = make_overflowing_aggregate()

    for position in portfolio.positions:
        assert assess_position_risk(position).max_loss == 1e308

    with pytest.raises(FinancialNumericalError):
        if interface == "portfolio":
            assess_portfolio_risk(portfolio)
        elif interface == "concentration":
            analyze_portfolio_concentration(portfolio)
        else:
            build_portfolio_risk_report(
                portfolio,
                market_data=data,
                limits=permissive_limits(),
                evaluated_at=evaluation_time(0),
            )


@pytest.mark.parametrize("dte", range(8))
def test_unlimited_risk_does_not_hide_concentration_overflow(dte):
    portfolio, data = make_overflowing_aggregate(
        include_unlimited=True
    )

    risk = assess_portfolio_risk(portfolio)

    assert risk.total_max_loss is None
    assert risk.unlimited_risk_positions == 1

    with pytest.raises(FinancialNumericalError):
        analyze_portfolio_concentration(portfolio)

    with pytest.raises(FinancialNumericalError):
        build_portfolio_risk_report(
            portfolio,
            market_data=data,
            limits=permissive_limits(),
            evaluated_at=evaluation_time(dte),
        )


SPREAD_CASES = (
    ("bull_put", 95, 100, 0.5, 2.0, 150.0, 350.0),
    ("bear_call", 105, 100, 0.5, 2.0, 150.0, 350.0),
    ("bull_call", 100, 105, 2.0, 0.5, 350.0, 150.0),
    ("bear_put", 105, 100, 2.0, 0.5, 350.0, 150.0),
)


@pytest.mark.parametrize(
    "strategy,long_strike,short_strike,long_price,short_price,profit,loss",
    SPREAD_CASES,
)
def test_spread_economics_preserve_valid_results(
    strategy,
    long_strike,
    short_strike,
    long_price,
    short_price,
    profit,
    loss,
):
    result = analyze_spread(
        strategy,
        long_strike,
        short_strike,
        long_price,
        short_price,
    )

    assert result.max_profit == profit
    assert result.max_loss == loss
    assert result.risk_reward_ratio == profit / loss

    assert max(
        result.expiration_pnl(long_strike),
        result.expiration_pnl(short_strike),
    ) == profit

    assert min(
        result.expiration_pnl(long_strike),
        result.expiration_pnl(short_strike),
    ) == -loss


@pytest.mark.parametrize(
    "strategy,long_strike,short_strike,long_price,short_price,profit,loss",
    SPREAD_CASES,
)
@pytest.mark.parametrize("quantity", [10**308, 10**400])
def test_spread_economics_overflow(
    strategy,
    long_strike,
    short_strike,
    long_price,
    short_price,
    profit,
    loss,
    quantity,
):
    with pytest.raises(FinancialNumericalError):
        analyze_spread(
            strategy,
            long_strike,
            short_strike,
            long_price,
            short_price,
            quantity=quantity,
        )


SUM_CASES = (
    (),
    (0,),
    (1, 2, 3),
    (1.0,),
    (1e16, 1.0, -1e16),
    (1e16, 1.0, 1.0, -1e16),
    (1e100, 1.0, -1e100),
    (0.1,) * 1000,
    (-0.1,) * 1000,
    (1, 0.1, -1, 0.2),
)


@pytest.mark.parametrize("values", SUM_CASES)
@pytest.mark.parametrize(
    "implementation",
    [checked_sum, _checked_stress_sum],
)
def test_exact_native_summation_parity(values, implementation):
    expected = sum(values)

    actual = implementation(
        iter(values),
        "summation parity",
    )

    assert actual == expected
    assert type(actual) is type(expected)


@pytest.mark.parametrize(
    "values",
    [
        (1e308, 1e308),
        (-1e308, -1e308),
        (float("inf"),),
        (float("-inf"),),
        (float("nan"),),
        (1.0, float("nan")),
        (10**400,),
    ],
)
@pytest.mark.parametrize(
    "implementation",
    [checked_sum, _checked_stress_sum],
)
def test_invalid_summation_rejected(values, implementation):
    with pytest.raises(FinancialNumericalError):
        implementation(
            iter(values),
            "invalid summation",
        )


@pytest.mark.parametrize(
    "operation",
    [
        lambda: 1.0 / 0.0,
        lambda: 1e308 * 1e308,
        lambda: float(10**400),
        lambda: float("nan"),
        lambda: float("inf"),
    ],
)
def test_checked_arithmetic_rejects_invalid_results(operation):
    with pytest.raises(FinancialNumericalError):
        checked_value(operation, "arithmetic boundary")


@pytest.mark.parametrize("exception_type", [TypeError, ValueError, RuntimeError])
def test_checked_arithmetic_preserves_unexpected_errors(exception_type):
    def operation():
        raise exception_type("Unexpected error")

    with pytest.raises(exception_type) as captured:
        checked_value(operation, "unexpected error")

    assert type(captured.value) is exception_type


def test_empty_portfolio_preserves_zero_risk():
    portfolio = Portfolio()

    risk = assess_portfolio_risk(portfolio)
    concentration = analyze_portfolio_concentration(portfolio)

    assert risk.total_max_loss == 0
    assert risk.total_capital_at_risk == 0
    assert risk.total_buying_power_requirement == 0
    assert concentration.defined_risk_total == 0.0
    assert concentration.risk_distribution_complete
