
from math import exp, isfinite, log, sqrt

from scipy.stats import norm


def probability_of_profit(
    *,
    spot: float,
    breakeven: float,
    time_to_expiry: float,
    volatility: float,
    direction: str,
    risk_free_rate: float = 0.0,
    dividend_yield: float = 0.0,
) -> float:
    """
    Estimate risk-neutral probability of finishing profitable at expiration.

    Parameters:
        spot: Current underlying price.
        breakeven: Spread's expiration breakeven price.
        time_to_expiry: Years until expiration.
        volatility: Annualized volatility as a decimal.
        direction: "above" or "below" breakeven.
        risk_free_rate: Annualized risk-free rate as a decimal.
        dividend_yield: Annualized dividend yield as a decimal.

    Returns:
        Probability between 0.0 and 1.0.

    Note:
        This is a risk-neutral model estimate, not a forecast of
        real-world trading success or the probability of an early exit.
    """

    values = (
        spot,
        breakeven,
        time_to_expiry,
        volatility,
        risk_free_rate,
        dividend_yield,
    )

    if not all(isfinite(value) for value in values):
        raise ValueError("All numerical inputs must be finite.")

    if spot <= 0 or breakeven <= 0:
        raise ValueError("Spot and breakeven must be positive.")

    if time_to_expiry <= 0:
        raise ValueError("Time to expiration must be positive.")

    if volatility <= 0:
        raise ValueError("Volatility must be positive.")

    if direction not in ("above", "below"):
        raise ValueError("Direction must be 'above' or 'below'.")

    d2 = (
        log(spot / breakeven)
        + (
            risk_free_rate
            - dividend_yield
            - 0.5 * volatility**2
        ) * time_to_expiry
    ) / (volatility * sqrt(time_to_expiry))

    if direction == "above":
        return float(norm.cdf(d2))

    return float(norm.cdf(-d2))
