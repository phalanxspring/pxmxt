
from dataclasses import dataclass
from datetime import date
from math import isfinite
from typing import Literal

from app.market_time import exchange_date
from app.analytics.pricing import (
    black_scholes,
    combine_greeks,
)


OptionType = Literal["call", "put"]
PositionSide = Literal["long", "short"]


@dataclass(frozen=True)
class OptionLeg:
    """One option contract position within a multi-leg trade."""

    underlying_symbol: str
    option_type: OptionType
    side: PositionSide
    strike: float
    expiration: date
    quantity: int
    multiplier: int = 100
    entry_price: float = 0.0

    def __post_init__(self):
        if not isinstance(self.underlying_symbol, str):
            raise ValueError("Underlying symbol must be a string.")

        if not self.underlying_symbol.strip():
            raise ValueError("Underlying symbol cannot be empty.")

        object.__setattr__(
            self,
            "underlying_symbol",
            self.underlying_symbol.strip().upper(),
        )

        if self.option_type not in ("call", "put"):
            raise ValueError("Option type must be call or put.")

        if self.side not in ("long", "short"):
            raise ValueError("Side must be long or short.")

        if not isinstance(self.expiration, date):
            raise ValueError("Expiration must be a date.")

        if (
            isinstance(self.strike, bool)
            or not isinstance(self.strike, (int, float))
            or not isfinite(self.strike)
            or self.strike <= 0
        ):
            raise ValueError("Strike must be finite and positive.")

        if (
            isinstance(self.entry_price, bool)
            or not isinstance(self.entry_price, (int, float))
            or not isfinite(self.entry_price)
            or self.entry_price < 0
        ):
            raise ValueError(
                "Entry price must be finite and nonnegative."
            )

        if (
            not isinstance(self.quantity, int)
            or isinstance(self.quantity, bool)
            or self.quantity <= 0
        ):
            raise ValueError("Quantity must be a positive integer.")

        if (
            not isinstance(self.multiplier, int)
            or isinstance(self.multiplier, bool)
            or self.multiplier <= 0
        ):
            raise ValueError("Multiplier must be a positive integer.")


@dataclass(frozen=True)
class OpenPosition:
    """A trade consisting of one or more option legs."""

    position_id: str
    strategy: str
    legs: tuple[OptionLeg, ...]

    def __post_init__(self):
        if not isinstance(self.position_id, str) or not self.position_id.strip():
            raise ValueError("Position ID cannot be empty.")

        if not isinstance(self.strategy, str) or not self.strategy.strip():
            raise ValueError("Strategy cannot be empty.")

        if not isinstance(self.legs, tuple) or not self.legs:
            raise ValueError("Position must contain at least one leg.")

        if not all(isinstance(leg, OptionLeg) for leg in self.legs):
            raise ValueError("All position legs must be OptionLeg objects.")

        underlying_symbols = {
            leg.underlying_symbol for leg in self.legs
        }

        if len(underlying_symbols) != 1:
            raise ValueError(
                "All legs in a position must use the same underlying."
            )

    @property
    def underlying_symbol(self) -> str:
        return self.legs[0].underlying_symbol

    @property
    def expirations(self) -> tuple[date, ...]:
        return tuple(sorted({
            leg.expiration for leg in self.legs
        }))


@dataclass(frozen=True)
class Portfolio:
    """Collection of independently tracked open positions."""

    positions: tuple[OpenPosition, ...] = ()

    def __post_init__(self):
        if not isinstance(self.positions, tuple):
            raise ValueError("Portfolio positions must be a tuple.")

        if not all(
            isinstance(position, OpenPosition)
            for position in self.positions
        ):
            raise ValueError(
                "All portfolio entries must be OpenPosition objects."
            )

        position_ids = [
            position.position_id for position in self.positions
        ]

        if len(position_ids) != len(set(position_ids)):
            raise ValueError("Portfolio position IDs must be unique.")

    @property
    def position_count(self) -> int:
        return len(self.positions)

    @property
    def leg_count(self) -> int:
        return sum(
            len(position.legs)
            for position in self.positions
        )


@dataclass(frozen=True)
class PortfolioGreeks:
    """Aggregated option Greeks across the portfolio."""

    delta: float
    gamma: float
    theta: float
    vega: float
    rho: float


@dataclass(frozen=True)
class PortfolioExposure:
    """Contract and expiration exposure grouped by underlying."""

    underlying_symbol: str
    position_count: int
    leg_count: int
    long_contracts: int
    short_contracts: int
    expirations: tuple[date, ...]


def portfolio_exposure(
    portfolio: Portfolio,
) -> list[PortfolioExposure]:
    """Summarize contract and expiration exposure by underlying."""

    symbols = sorted({
        position.underlying_symbol
        for position in portfolio.positions
    })

    results = []

    for symbol in symbols:
        positions = [
            position
            for position in portfolio.positions
            if position.underlying_symbol == symbol
        ]

        legs = [
            leg
            for position in positions
            for leg in position.legs
        ]

        results.append(
            PortfolioExposure(
                underlying_symbol=symbol,
                position_count=len(positions),
                leg_count=len(legs),
                long_contracts=sum(
                    leg.quantity
                    for leg in legs
                    if leg.side == "long"
                ),
                short_contracts=sum(
                    leg.quantity
                    for leg in legs
                    if leg.side == "short"
                ),
                expirations=tuple(sorted({
                    leg.expiration for leg in legs
                })),
            )
        )

    return results


def calculate_portfolio_greeks(
    portfolio: Portfolio,
    *,
    market_data: dict[str, dict],
    valuation_date: date | None = None,
) -> PortfolioGreeks:
    """
    Calculate aggregate Greeks across all open option positions.

    Market data is keyed by option contract identity:

        {
            "AAPL|call|200|2027-01-15": {
                "spot": 195.0,
                "volatility": 0.25,
                "risk_free_rate": 0.04,
                "dividend_yield": 0.005,
            }
        }

    Greek outputs are scaled by contract quantity and multiplier.

    Units:
        Delta: underlying-share equivalents.
        Gamma: delta change per $1 underlying move.
        Theta: dollars per year.
        Vega: dollars per 1.00 volatility change.
        Rho: dollars per 1.00 interest-rate change.

    Uses Black-Scholes estimates and assumes European exercise.
    """

    if valuation_date is None:
        valuation_date = exchange_date()

    if not isinstance(valuation_date, date):
        raise ValueError("Valuation date must be a date.")

    legs = []

    for position in portfolio.positions:
        for leg in position.legs:
            key = (
                f"{leg.underlying_symbol}|"
                f"{leg.option_type}|"
                f"{leg.strike}|"
                f"{leg.expiration.isoformat()}"
            )

            if key not in market_data:
                raise ValueError(
                    f"Missing market data for option leg: {key}"
                )

            data = market_data[key]

            try:
                spot = data["spot"]
                volatility = data["volatility"]
                risk_free_rate = data.get("risk_free_rate", 0.0)
                dividend_yield = data.get("dividend_yield", 0.0)
            except (KeyError, AttributeError) as exc:
                raise ValueError(
                    f"Invalid market data for option leg: {key}"
                ) from exc

            days_remaining = (
                leg.expiration - valuation_date
            ).days

            if days_remaining <= 0:
                raise ValueError(
                    f"Option has expired or expires today: {key}"
                )

            time_to_expiry = days_remaining / 365.0

            greeks = black_scholes(
                option_type=leg.option_type,
                spot=spot,
                strike=leg.strike,
                time_to_expiry=time_to_expiry,
                volatility=volatility,
                risk_free_rate=risk_free_rate,
                dividend_yield=dividend_yield,
            )

            direction = 1 if leg.side == "long" else -1

            legs.append(
                (
                    greeks,
                    direction,
                    leg.quantity * leg.multiplier,
                )
            )

    if not legs:
        return PortfolioGreeks(
            delta=0.0,
            gamma=0.0,
            theta=0.0,
            vega=0.0,
            rho=0.0,
        )

    totals = combine_greeks(legs)

    return PortfolioGreeks(
        delta=totals["delta"],
        gamma=totals["gamma"],
        theta=totals["theta"],
        vega=totals["vega"],
        rho=totals["rho"],
    )
