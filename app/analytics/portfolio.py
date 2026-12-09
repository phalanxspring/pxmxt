
from dataclasses import dataclass
from datetime import date, datetime, timezone
from math import isfinite
from typing import Literal

from app.analytics.valuation_inputs import validate_market_data
from app.analytics.exceptions import (
    FinancialMarketDataError,
    FinancialContractMetadataError,
    FinancialExpirationError,
    FinancialNumericalError,
)
from app.market_time import exchange_date
from app.data.options import OptionContract
from app.expiration_time import (
    ExpirationTiming,
    resolve_expiration_timing,
)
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
    contract: OptionContract | None = None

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

        if type(self.expiration) is not date:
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

        if self.contract is not None:
            if not isinstance(self.contract, OptionContract):
                raise TypeError(
                    "Contract must be an OptionContract."
                )

            for field in (
                "underlying_symbol",
                "option_type",
                "strike",
                "expiration",
                "multiplier",
            ):
                if getattr(self, field) != getattr(self.contract, field):
                    raise ValueError(
                        f"Portfolio leg contract mismatch: {field}"
                    )

    @classmethod
    def from_contract(
        cls,
        contract: OptionContract,
        *,
        side: PositionSide,
        quantity: int,
        entry_price: float = 0.0,
    ) -> "OptionLeg":
        """Create a portfolio leg from normalized contract terms."""
        if not isinstance(contract, OptionContract):
            raise TypeError(
                "Contract must be an OptionContract."
            )

        return cls(
            underlying_symbol=contract.underlying_symbol,
            option_type=contract.option_type,
            side=side,
            strike=contract.strike,
            expiration=contract.expiration,
            quantity=quantity,
            multiplier=contract.multiplier,
            entry_price=entry_price,
            contract=contract,
        )

    def resolve_timing(
        self,
        *,
        evaluated_at: datetime,
    ) -> ExpirationTiming:
        """Resolve timing using established contract metadata."""
        if self.contract is None:
            raise FinancialContractMetadataError(
                "Portfolio leg requires normalized contract metadata."
            )

        return resolve_expiration_timing(
            self.contract,
            evaluated_at=evaluated_at,
        )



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
    """Aggregated option Greeks across the portfolio.

    Native units:
        Delta: underlying-share equivalents.
        Gamma: delta change per USD underlying move.
        Theta: USD per calendar year.
        Vega: USD per 1.00 volatility change.
        Rho: USD per 1.00 interest-rate change.

    Normalized properties preserve the native signed
    sensitivities and use the pricing model's 365-day year.

    These are instantaneous local sensitivities, not
    forecasts of realized profit, loss, or time decay.
    """

    delta: float
    gamma: float
    theta: float
    vega: float
    rho: float

    @property
    def theta_per_day(self) -> float:
        """Signed theta in USD per calendar day."""
        return self.theta / 365.0

    @property
    def theta_per_hour(self) -> float:
        """Signed theta in USD per elapsed hour."""
        return self.theta / (365.0 * 24.0)

    @property
    def theta_per_minute(self) -> float:
        """Signed theta in USD per elapsed minute."""
        return self.theta / (365.0 * 1440.0)

    @property
    def theta_per_second(self) -> float:
        """Signed theta in USD per elapsed second."""
        return self.theta / (365.0 * 86400.0)

    @property
    def vega_per_volatility_point(self) -> float:
        """Signed vega per one percentage-point IV change."""
        return self.vega / 100.0

    @property
    def rho_per_rate_point(self) -> float:
        """Signed rho per one percentage-point rate change."""
        return self.rho / 100.0

    @property
    def rho_per_basis_point(self) -> float:
        """Signed rho per one basis-point rate change."""
        return self.rho / 10000.0


@dataclass(frozen=True)
class PositionGreeks:
    """Signed, contract-scaled Greeks for one open position."""

    position_id: str
    underlying_symbol: str
    strategy: str
    leg_count: int
    greeks: PortfolioGreeks
    gross_greeks: PortfolioGreeks | None = None


@dataclass(frozen=True)
class UnderlyingGreeks:
    """Signed, contract-scaled Greeks for one underlying."""

    underlying_symbol: str
    position_count: int
    leg_count: int
    greeks: PortfolioGreeks
    gross_greeks: PortfolioGreeks | None = None


@dataclass(frozen=True)
class PortfolioGreekBreakdown:
    """Portfolio net and gross Greek exposure breakdown.

    Gross sensitivities sum absolute contract-scaled leg
    exposures before position or underlying netting.

    Gross exposure is diagnostic and is not maximum loss,
    margin, or a forecast of realized portfolio changes.

    None denotes gross exposure unavailable in a manually
    constructed or legacy breakdown.
    """

    net_greeks: PortfolioGreeks
    position_greeks: tuple[PositionGreeks, ...]
    evaluated_at: datetime | None
    valuation_date: date
    underlying_greeks: tuple[UnderlyingGreeks, ...] = ()
    gross_greeks: PortfolioGreeks | None = None

    @property
    def underlying_count(self) -> int:
        return len(self.underlying_greeks)

    @property
    def position_count(self) -> int:
        return len(self.position_greeks)

    @property
    def leg_count(self) -> int:
        return sum(
            position.leg_count
            for position in self.position_greeks
        )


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


def _aggregate_greek_legs(legs: list) -> PortfolioGreeks:
    """Aggregate already-priced, signed and scaled option legs."""

    if not legs:
        return PortfolioGreeks(
            delta=0.0,
            gamma=0.0,
            theta=0.0,
            vega=0.0,
            rho=0.0,
        )

    totals = combine_greeks(legs)

    if not all(
        isfinite(totals[name])
        for name in ("delta", "gamma", "theta", "vega", "rho")
    ):
        raise FinancialNumericalError("Nonfinite net Greek exposure.")

    return PortfolioGreeks(
        delta=totals["delta"],
        gamma=totals["gamma"],
        theta=totals["theta"],
        vega=totals["vega"],
        rho=totals["rho"],
    )


def _aggregate_gross_greek_legs(
    legs: list,
) -> PortfolioGreeks:
    """Sum absolute contract-scaled individual leg Greeks."""

    totals = {
        "delta": 0.0,
        "gamma": 0.0,
        "theta": 0.0,
        "vega": 0.0,
        "rho": 0.0,
    }

    for greeks, direction, quantity in legs:
        scale = direction * quantity

        for name in totals:
            try:
                exposure = abs(getattr(greeks, name) * scale)
            except (OverflowError, FloatingPointError) as exc:
                raise FinancialNumericalError(
                    f"Nonfinite gross {name} exposure."
                ) from exc

            if not isfinite(exposure):
                raise FinancialNumericalError(
                    f"Nonfinite gross {name} exposure."
                )

            try:
                totals[name] += exposure
            except (OverflowError, FloatingPointError) as exc:
                raise FinancialNumericalError(
                    f"Nonfinite aggregate gross {name} exposure."
                ) from exc

            if not isfinite(totals[name]):
                raise FinancialNumericalError(
                    f"Nonfinite aggregate gross {name} exposure."
                )

    return PortfolioGreeks(
        delta=totals["delta"],
        gamma=totals["gamma"],
        theta=totals["theta"],
        vega=totals["vega"],
        rho=totals["rho"],
    )


def calculate_portfolio_greek_breakdown(
    portfolio: Portfolio,
    *,
    market_data: dict[str, dict],
    valuation_date: date | None = None,
    evaluated_at: datetime | None = None,
) -> PortfolioGreekBreakdown:
    """
    Calculate portfolio, position and underlying option Greeks.

    Each leg is priced once per evaluation. All aggregation
    levels reuse those priced legs.

    Gross Greeks sum absolute individual leg sensitivities
    after direction, quantity and multiplier scaling.

    Net and gross values use identical native units.
    Gross values do not offset opposing leg sensitivities.

    Underlying results preserve independent signed exposures
    and are ordered deterministically by underlying symbol.

    Portfolio net aggregation preserves the original leg
    traversal order and contract scaling.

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

    evaluated_at enables contract-aware fractional valuation.
    valuation_date retains the transitional legacy date-based path.
    The two valuation inputs are mutually exclusive.
    """

    if evaluated_at is not None:
        if valuation_date is not None:
            raise ValueError(
                "valuation_date and evaluated_at are mutually exclusive."
            )

        if (
            not isinstance(evaluated_at, datetime)
            or evaluated_at.utcoffset() is None
        ):
            raise ValueError(
                "Evaluation timestamp must include a timezone."
            )

        evaluated_at = evaluated_at.astimezone(timezone.utc)

    else:
        if valuation_date is None:
            valuation_date = exchange_date()

        if type(valuation_date) is not date:
            raise ValueError("Valuation date must be a date.")

    if not isinstance(market_data, dict):
        raise FinancialMarketDataError(
            "Market data must be a dictionary."
        )

    legs = []
    position_results = []
    underlying_legs = {}
    underlying_position_counts = {}

    for position in portfolio.positions:
        position_legs = []

        symbol = position.underlying_symbol

        if symbol not in underlying_legs:
            underlying_legs[symbol] = []
            underlying_position_counts[symbol] = 0

        underlying_position_counts[symbol] += 1

        for leg in position.legs:
            key = (
                f"{leg.underlying_symbol}|"
                f"{leg.option_type}|"
                f"{leg.strike}|"
                f"{leg.expiration.isoformat()}"
            )

            if key not in market_data:
                raise FinancialMarketDataError(
                    f"Missing market data for option leg: {key}"
                )

            (
                spot,
                volatility,
                risk_free_rate,
                dividend_yield,
            ) = validate_market_data(market_data[key], key)

            if evaluated_at is not None:
                timing = leg.resolve_timing(
                    evaluated_at=evaluated_at,
                )

                if timing.expired:
                    raise FinancialExpirationError(
                        f"Option has reached its model expiration: {key}"
                    )

                time_to_expiry = timing.time_to_expiry

            else:
                # Transitional compatibility path.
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

            priced_leg = (
                greeks,
                direction,
                leg.quantity * leg.multiplier,
            )

            legs.append(priced_leg)
            position_legs.append(priced_leg)
            underlying_legs[symbol].append(priced_leg)

        position_results.append(
            PositionGreeks(
                position_id=position.position_id,
                underlying_symbol=position.underlying_symbol,
                strategy=position.strategy,
                leg_count=len(position_legs),
                greeks=_aggregate_greek_legs(position_legs),
                gross_greeks=_aggregate_gross_greek_legs(
                    position_legs
                ),
            )
        )

    reporting_date = (
        exchange_date(evaluated_at)
        if evaluated_at is not None
        else valuation_date
    )

    underlying_results = tuple(
        UnderlyingGreeks(
            underlying_symbol=symbol,
            position_count=underlying_position_counts[symbol],
            leg_count=len(underlying_legs[symbol]),
            greeks=_aggregate_greek_legs(
                underlying_legs[symbol]
            ),
            gross_greeks=_aggregate_gross_greek_legs(
                underlying_legs[symbol]
            ),
        )
        for symbol in sorted(underlying_legs)
    )

    return PortfolioGreekBreakdown(
        net_greeks=_aggregate_greek_legs(legs),
        position_greeks=tuple(position_results),
        evaluated_at=evaluated_at,
        valuation_date=reporting_date,
        underlying_greeks=underlying_results,
        gross_greeks=_aggregate_gross_greek_legs(legs),
    )


def calculate_portfolio_greeks(
    portfolio: Portfolio,
    *,
    market_data: dict[str, dict],
    valuation_date: date | None = None,
    evaluated_at: datetime | None = None,
) -> PortfolioGreeks:
    """Calculate net portfolio Greeks using the shared engine.

    Preserves the existing return model, native units,
    contract scaling, and valuation interfaces.
    """

    return calculate_portfolio_greek_breakdown(
        portfolio,
        market_data=market_data,
        valuation_date=valuation_date,
        evaluated_at=evaluated_at,
    ).net_greeks
