
from dataclasses import dataclass
from math import exp, isfinite, log, sqrt

from scipy.stats import norm

from app.analytics.spreads import SpreadAnalysis


@dataclass(frozen=True)
class SpreadExpectedValue:
    expected_gross_pnl: float
    commission_cost: float
    expected_net_pnl: float
    expected_return_on_risk: float


def expected_call_intrinsic(
    *,
    spot: float,
    strike: float,
    time_to_expiry: float,
    volatility: float,
    risk_free_rate: float,
    dividend_yield: float,
) -> float:
    """Expected undiscounted call intrinsic value at expiration."""

    d1 = (
        log(spot / strike)
        + (
            risk_free_rate
            - dividend_yield
            + 0.5 * volatility**2
        ) * time_to_expiry
    ) / (volatility * sqrt(time_to_expiry))

    d2 = d1 - volatility * sqrt(time_to_expiry)

    return (
        spot
        * exp((risk_free_rate - dividend_yield) * time_to_expiry)
        * norm.cdf(d1)
        - strike * norm.cdf(d2)
    )


def expected_put_intrinsic(
    *,
    spot: float,
    strike: float,
    time_to_expiry: float,
    volatility: float,
    risk_free_rate: float,
    dividend_yield: float,
) -> float:
    """Expected undiscounted put intrinsic value at expiration."""

    d1 = (
        log(spot / strike)
        + (
            risk_free_rate
            - dividend_yield
            + 0.5 * volatility**2
        ) * time_to_expiry
    ) / (volatility * sqrt(time_to_expiry))

    d2 = d1 - volatility * sqrt(time_to_expiry)

    return (
        strike * norm.cdf(-d2)
        - spot
        * exp((risk_free_rate - dividend_yield) * time_to_expiry)
        * norm.cdf(-d1)
    )


def calculate_expected_value(
    analysis: SpreadAnalysis,
    *,
    spot: float,
    time_to_expiry: float,
    volatility: float,
    risk_free_rate: float = 0.0,
    dividend_yield: float = 0.0,
    commission_per_contract_per_leg: float = 0.0,
) -> SpreadExpectedValue:
    """
    Calculate expected expiration P/L for a vertical options spread.

    Volatility, interest rate, and dividend yield are annualized decimals.

    Commission is specified per contract per leg. A vertical spread
    has two legs, so commissions are charged on both legs.

    Expected P/L is undiscounted and expressed in account currency.
    """

    values = (
        spot,
        time_to_expiry,
        volatility,
        risk_free_rate,
        dividend_yield,
        commission_per_contract_per_leg,
    )

    if not all(isfinite(value) for value in values):
        raise ValueError("All numerical inputs must be finite.")

    if spot <= 0:
        raise ValueError("Spot price must be positive.")

    if time_to_expiry <= 0:
        raise ValueError("Time to expiration must be positive.")

    if volatility <= 0:
        raise ValueError("Volatility must be positive.")

    if commission_per_contract_per_leg < 0:
        raise ValueError("Commission cannot be negative.")

    if analysis.option_type not in ("call", "put"):
        raise ValueError("Unsupported option type.")

    intrinsic_function = (
        expected_call_intrinsic
        if analysis.option_type == "call"
        else expected_put_intrinsic
    )

    long_expected = intrinsic_function(
        spot=spot,
        strike=analysis.long_strike,
        time_to_expiry=time_to_expiry,
        volatility=volatility,
        risk_free_rate=risk_free_rate,
        dividend_yield=dividend_yield,
    )

    short_expected = intrinsic_function(
        spot=spot,
        strike=analysis.short_strike,
        time_to_expiry=time_to_expiry,
        volatility=volatility,
        risk_free_rate=risk_free_rate,
        dividend_yield=dividend_yield,
    )

    expected_pnl_per_share = (
        long_expected
        - short_expected
        + analysis.net_credit
    )

    scale = analysis.quantity * analysis.multiplier

    expected_gross_pnl = expected_pnl_per_share * scale

    commission_cost = (
        commission_per_contract_per_leg
        * analysis.quantity
        * 2
    )

    expected_net_pnl = expected_gross_pnl - commission_cost

    total_max_loss = analysis.max_loss + commission_cost

    expected_return_on_risk = (
        expected_net_pnl / total_max_loss
    )

    return SpreadExpectedValue(
        expected_gross_pnl=expected_gross_pnl,
        commission_cost=commission_cost,
        expected_net_pnl=expected_net_pnl,
        expected_return_on_risk=expected_return_on_risk,
    )
