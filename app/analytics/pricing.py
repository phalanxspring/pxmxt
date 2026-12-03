from dataclasses import dataclass
from math import exp, isfinite, log, sqrt
from typing import Literal

from scipy.optimize import brentq
from scipy.stats import norm


OptionType = Literal["call", "put"]


@dataclass(frozen=True)
class OptionGreeks:
    option_type: str
    price: float
    delta: float
    gamma: float
    theta: float
    vega: float
    rho: float


def _validate_inputs(
    option_type: str,
    spot: float,
    strike: float,
    time_to_expiry: float,
    volatility: float,
    risk_free_rate: float,
    dividend_yield: float,
) -> None:

    if option_type not in ("call", "put"):
        raise ValueError("Option type must be 'call' or 'put'.")

    values = (
        spot,
        strike,
        time_to_expiry,
        volatility,
        risk_free_rate,
        dividend_yield,
    )

    if not all(isfinite(v) for v in values):
        raise ValueError("All inputs must be finite.")

    if spot <= 0 or strike <= 0:
        raise ValueError("Spot and strike must be positive.")

    if time_to_expiry <= 0:
        raise ValueError("Time to expiry must be positive.")

    if volatility <= 0:
        raise ValueError("Volatility must be positive.")


def black_scholes(
    option_type: OptionType,
    spot: float,
    strike: float,
    time_to_expiry: float,
    volatility: float,
    risk_free_rate: float = 0.0,
    dividend_yield: float = 0.0,
) -> OptionGreeks:
    """
    European Black-Scholes option pricing.

    Time is measured in years.
    Volatility, interest rate and dividend yield use decimals.

    Theta: price change per calendar year.
    Vega: price change per 1.00 change in volatility.
    Rho: price change per 1.00 change in interest rate.
    """

    _validate_inputs(
        option_type,
        spot,
        strike,
        time_to_expiry,
        volatility,
        risk_free_rate,
        dividend_yield,
    )

    sqrt_t = sqrt(time_to_expiry)

    d1 = (
        log(spot / strike)
        + (
            risk_free_rate
            - dividend_yield
            + 0.5 * volatility**2
        ) * time_to_expiry
    ) / (volatility * sqrt_t)

    d2 = d1 - volatility * sqrt_t

    discount_r = exp(-risk_free_rate * time_to_expiry)
    discount_q = exp(-dividend_yield * time_to_expiry)

    density = norm.pdf(d1)

    gamma = (
        discount_q * density
        / (spot * volatility * sqrt_t)
    )

    vega = (
        spot * discount_q * density * sqrt_t
    )

    if option_type == "call":
        price = (
            spot * discount_q * norm.cdf(d1)
            - strike * discount_r * norm.cdf(d2)
        )

        delta = discount_q * norm.cdf(d1)

        theta = (
            -spot * discount_q * density * volatility
            / (2 * sqrt_t)
            - risk_free_rate * strike * discount_r * norm.cdf(d2)
            + dividend_yield * spot * discount_q * norm.cdf(d1)
        )

        rho = (
            strike * time_to_expiry * discount_r * norm.cdf(d2)
        )

    else:
        price = (
            strike * discount_r * norm.cdf(-d2)
            - spot * discount_q * norm.cdf(-d1)
        )

        delta = discount_q * (norm.cdf(d1) - 1)

        theta = (
            -spot * discount_q * density * volatility
            / (2 * sqrt_t)
            + risk_free_rate * strike * discount_r * norm.cdf(-d2)
            - dividend_yield * spot * discount_q * norm.cdf(-d1)
        )

        rho = (
            -strike * time_to_expiry * discount_r * norm.cdf(-d2)
        )

    return OptionGreeks(
        option_type=option_type,
        price=price,
        delta=delta,
        gamma=gamma,
        theta=theta,
        vega=vega,
        rho=rho,
    )


def implied_volatility(
    option_type: OptionType,
    market_price: float,
    spot: float,
    strike: float,
    time_to_expiry: float,
    risk_free_rate: float = 0.0,
    dividend_yield: float = 0.0,
    min_volatility: float = 0.0001,
    max_volatility: float = 5.0,
) -> float:
    """
    Calculate European implied volatility from an option price.

    Returns volatility as a decimal, e.g. 0.25 = 25%.
    """

    if not isfinite(market_price) or market_price <= 0:
        raise ValueError("Market price must be finite and positive.")

    if (
        not isfinite(min_volatility)
        or not isfinite(max_volatility)
        or min_volatility <= 0
        or max_volatility <= min_volatility
    ):
        raise ValueError("Invalid volatility search interval.")

    # Validate common pricing inputs.
    _validate_inputs(
        option_type,
        spot,
        strike,
        time_to_expiry,
        min_volatility,
        risk_free_rate,
        dividend_yield,
    )

    discount_r = exp(-risk_free_rate * time_to_expiry)
    discount_q = exp(-dividend_yield * time_to_expiry)

    if option_type == "call":
        lower_bound = max(
            spot * discount_q - strike * discount_r, 0.0
        )
        upper_bound = spot * discount_q
    elif option_type == "put":
        lower_bound = max(
            strike * discount_r - spot * discount_q, 0.0
        )
        upper_bound = strike * discount_r
    else:
        raise ValueError("Option type must be 'call' or 'put'.")

    tolerance = 1e-10

    if (
        market_price <= lower_bound + tolerance
        or market_price >= upper_bound - tolerance
    ):
        raise ValueError(
            "Market price is outside the valid implied-volatility "
            "bounds or too close to a boundary."
        )

    def pricing_error(volatility: float) -> float:
        theoretical = black_scholes(
            option_type,
            spot,
            strike,
            time_to_expiry,
            volatility,
            risk_free_rate,
            dividend_yield,
        ).price

        return theoretical - market_price

    low_error = pricing_error(min_volatility)
    high_error = pricing_error(max_volatility)

    if low_error * high_error > 0:
        raise ValueError(
            "Implied volatility is outside the configured search interval."
        )

    return brentq(
        pricing_error,
        min_volatility,
        max_volatility,
        xtol=1e-12,
    )


def combine_greeks(
    legs: list[tuple[OptionGreeks, int, int]],
) -> dict[str, float]:
    """
    Combine option Greeks for a multi-leg position.

    Each leg is:
        (option_greeks, position, quantity)

    Position: +1 for long, -1 for short.
    Quantity: positive number of contracts.

    Results are per share, before contract multipliers.
    """

    if not legs:
        raise ValueError("At least one option leg is required.")

    totals = {
        "price": 0.0,
        "delta": 0.0,
        "gamma": 0.0,
        "theta": 0.0,
        "vega": 0.0,
        "rho": 0.0,
    }

    for greeks, position, quantity in legs:
        if position not in (-1, 1):
            raise ValueError("Position must be +1 or -1.")

        if (
            not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity <= 0
        ):
            raise ValueError("Quantity must be a positive integer.")

        scale = position * quantity

        for metric in totals:
            totals[metric] += getattr(greeks, metric) * scale

    return totals
