from app.analytics.exceptions import FinancialNumericalError

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from math import isfinite
from typing import Literal

from app.analytics.valuation_inputs import validate_market_data
from app.analytics.numerical import checked_sum

from app.analytics.exceptions import (
    FinancialMarketDataError,
    FinancialExpirationError,
)
from app.market_time import exchange_date
from app.analytics.portfolio import Portfolio, OptionLeg
from app.analytics.pricing import black_scholes


# ============================================================
# Scenario models
# ============================================================

def _scenario_horizon(
    days_forward: int,
    seconds_forward: float,
) -> timedelta:
    """Validate and construct an elapsed scenario horizon."""

    if (
        not isinstance(days_forward, int)
        or isinstance(days_forward, bool)
        or days_forward < 0
    ):
        raise ValueError(
            "Days forward must be a nonnegative integer."
        )

    if (
        isinstance(seconds_forward, bool)
        or not isinstance(seconds_forward, (int, float))
        or seconds_forward < 0
    ):
        raise ValueError(
            "Seconds forward must be a finite nonnegative number."
        )

    try:
        if not isfinite(seconds_forward):
            raise ValueError(
                "Seconds forward must be a finite nonnegative number."
            )

        if 0 < seconds_forward < 0.000001:
            raise ValueError(
                "Positive seconds forward must be at least one microsecond."
            )

        return timedelta(
            days=days_forward,
            seconds=seconds_forward,
        )

    except OverflowError as exc:
        raise ValueError(
            "Scenario horizon exceeds supported time range."
        ) from exc


@dataclass(frozen=True)
class StressScenario:
    """Hypothetical market conditions for portfolio stress testing."""

    name: str
    underlying_change_pct: float
    volatility_change: float
    days_forward: int = 0
    seconds_forward: float = 0.0

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Scenario name cannot be empty.")

        if (
            isinstance(self.underlying_change_pct, bool)
            or not isinstance(self.underlying_change_pct, (int, float))
            or not isfinite(self.underlying_change_pct)
            or self.underlying_change_pct <= -100
        ):
            raise ValueError(
                "Underlying change must be finite and greater than -100%."
            )

        if (
            isinstance(self.volatility_change, bool)
            or not isinstance(self.volatility_change, (int, float))
            or not isfinite(self.volatility_change)
        ):
            raise ValueError("Volatility change must be finite.")

        _scenario_horizon(
            self.days_forward,
            self.seconds_forward,
        )

    @property
    def horizon(self) -> timedelta:
        """Total elapsed scenario duration."""

        return _scenario_horizon(
            self.days_forward,
            self.seconds_forward,
        )

    @property
    def total_seconds_forward(self) -> float:
        """Total elapsed duration in seconds."""

        return self.horizon.total_seconds()


@dataclass(frozen=True)
class UnderlyingStress:
    """Market shock applied to one underlying symbol."""

    underlying_symbol: str
    underlying_change_pct: float
    volatility_change: float

    def __post_init__(self):
        if (
            not isinstance(self.underlying_symbol, str)
            or not self.underlying_symbol.strip()
        ):
            raise ValueError("Underlying symbol cannot be empty.")

        object.__setattr__(
            self,
            "underlying_symbol",
            self.underlying_symbol.strip().upper(),
        )

        if (
            isinstance(self.underlying_change_pct, bool)
            or not isinstance(self.underlying_change_pct, (int, float))
            or not isfinite(self.underlying_change_pct)
            or self.underlying_change_pct <= -100
        ):
            raise ValueError(
                "Underlying change must be finite and greater than -100%."
            )

        if (
            isinstance(self.volatility_change, bool)
            or not isinstance(self.volatility_change, (int, float))
            or not isfinite(self.volatility_change)
        ):
            raise ValueError("Volatility change must be finite.")


@dataclass(frozen=True)
class MultiUnderlyingStressScenario:
    """A scenario containing different shocks per underlying."""

    name: str
    underlying_stresses: tuple[UnderlyingStress, ...]
    days_forward: int = 0
    seconds_forward: float = 0.0

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Scenario name cannot be empty.")

        if (
            not isinstance(self.underlying_stresses, tuple)
            or not self.underlying_stresses
        ):
            raise ValueError(
                "At least one underlying stress is required."
            )

        if not all(
            isinstance(stress, UnderlyingStress)
            for stress in self.underlying_stresses
        ):
            raise ValueError(
                "All underlying stresses must be UnderlyingStress objects."
            )

        symbols = [
            stress.underlying_symbol
            for stress in self.underlying_stresses
        ]

        if len(symbols) != len(set(symbols)):
            raise ValueError(
                "Each underlying may appear only once per scenario."
            )

        _scenario_horizon(
            self.days_forward,
            self.seconds_forward,
        )

    @property
    def horizon(self) -> timedelta:
        """Total elapsed scenario duration."""

        return _scenario_horizon(
            self.days_forward,
            self.seconds_forward,
        )

    @property
    def total_seconds_forward(self) -> float:
        """Total elapsed duration in seconds."""

        return self.horizon.total_seconds()


# ============================================================
# Result models
# ============================================================

@dataclass(frozen=True)
class StressExpirationDiagnostics:
    """Model timing provenance, not actual settlement evidence."""

    evaluated_at: datetime
    stressed_at: datetime
    valuation_expiry_at: datetime
    current_remaining_seconds: float
    stressed_remaining_seconds: float
    expiration_crossed: bool
    stressed_valuation_method: Literal[
        "fractional_black_scholes",
        "hypothetical_expiration_payoff",
    ]


@dataclass(frozen=True)
class LegStressResult:
    """Stressed valuation of one option leg."""

    underlying_symbol: str
    option_type: str
    side: str
    strike: float
    expiration: date
    quantity: int
    multiplier: int
    current_option_price: float
    stressed_option_price: float
    current_position_value: float
    stressed_position_value: float
    pnl_change: float
    expiration_diagnostics: StressExpirationDiagnostics | None = None

    @property
    def expiration_crossed(self) -> bool | None:
        """Return None when precise expiration timing is unavailable."""

        if self.expiration_diagnostics is None:
            return None

        return self.expiration_diagnostics.expiration_crossed


@dataclass(frozen=True)
class PositionStressResult:
    """Aggregated stress result for one open position."""

    position_id: str
    underlying_symbol: str
    strategy: str
    current_value: float
    stressed_value: float
    pnl_change: float
    leg_results: tuple[LegStressResult, ...]

    @property
    def expiration_crossing_count(self) -> int | None:
        """Count crossing legs, preserving unknown timing."""

        if any(
            leg.expiration_crossed is None
            for leg in self.leg_results
        ):
            return None

        return sum(
            leg.expiration_crossed is True
            for leg in self.leg_results
        )


@dataclass(frozen=True)
class PortfolioStressResult:
    """Aggregated stress result for an entire portfolio."""

    scenario_name: str
    position_count: int
    current_value: float
    stressed_value: float
    pnl_change: float
    position_results: tuple[PositionStressResult, ...]
    evaluated_at: datetime | None = None
    stressed_at: datetime | None = None

    @property
    def expiration_crossing_count(self) -> int | None:
        """Count crossing legs across all positions."""

        counts = tuple(
            position.expiration_crossing_count
            for position in self.position_results
        )

        if any(count is None for count in counts):
            return None

        return sum(counts)


@dataclass(frozen=True)
class UnderlyingStressResult:
    """Aggregated stress results for one underlying."""

    underlying_symbol: str
    position_count: int
    current_value: float
    stressed_value: float
    pnl_change: float


@dataclass(frozen=True)
class MultiUnderlyingStressResult:
    """Portfolio-wide results for a multi-underlying scenario."""

    scenario_name: str
    position_count: int
    current_value: float
    stressed_value: float
    pnl_change: float
    underlying_results: tuple[UnderlyingStressResult, ...]
    position_results: tuple[PositionStressResult, ...]
    evaluated_at: datetime | None = None
    stressed_at: datetime | None = None

    @property
    def expiration_crossing_count(self) -> int | None:
        """Count crossing legs across all positions."""

        counts = tuple(
            position.expiration_crossing_count
            for position in self.position_results
        )

        if any(count is None for count in counts):
            return None

        return sum(counts)


# ============================================================
# Market data validation
# ============================================================

def _validate_market_data(
    data: dict,
    key: str,
) -> tuple[float, float, float, float]:
    """Validate and extract option valuation inputs."""

    return validate_market_data(data, key)


def _contract_key(leg: OptionLeg) -> str:
    return (
        f"{leg.underlying_symbol}|"
        f"{leg.option_type}|"
        f"{leg.strike}|"
        f"{leg.expiration.isoformat()}"
    )


# ============================================================
# Option valuation
# ============================================================

def _resolve_valuation_inputs(
    valuation_date: date | None,
    evaluated_at: datetime | None,
) -> tuple[date | None, datetime | None]:
    """Validate mutually exclusive valuation inputs."""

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

        return None, evaluated_at.astimezone(timezone.utc)

    if valuation_date is None:
        valuation_date = exchange_date()

    if type(valuation_date) is not date:
        raise ValueError("Valuation date must be a date.")

    return valuation_date, None


def _option_price(
    leg: OptionLeg,
    *,
    spot: float,
    volatility: float,
    risk_free_rate: float,
    dividend_yield: float,
    valuation_date: date | None,
    evaluated_at: datetime | None = None,
    allow_expiration_payoff: bool = False,
) -> float:
    """Calculate theoretical option value at the selected instant."""

    if evaluated_at is not None:
        timing = leg.resolve_timing(
            evaluated_at=evaluated_at,
        )

        if timing.expired:
            if not allow_expiration_payoff:
                raise FinancialExpirationError(
                    "Option has reached its model expiration "
                    "and requires reconciliation: "
                    + _contract_key(leg)
                )

            if leg.option_type == "call":
                return max(spot - leg.strike, 0.0)

            return max(leg.strike - spot, 0.0)

        time_to_expiry = timing.time_to_expiry

    else:
        # Transitional compatibility path.
        days_remaining = (leg.expiration - valuation_date).days

        if days_remaining <= 0:
            if leg.option_type == "call":
                return max(spot - leg.strike, 0.0)

            return max(leg.strike - spot, 0.0)

        time_to_expiry = days_remaining / 365.0

    return black_scholes(
        option_type=leg.option_type,
        spot=spot,
        strike=leg.strike,
        time_to_expiry=time_to_expiry,
        volatility=volatility,
        risk_free_rate=risk_free_rate,
        dividend_yield=dividend_yield,
    ).price


def _stressed_date(
    valuation_date: date,
    days_forward: int,
) -> date:
    return date.fromordinal(
        valuation_date.toordinal() + days_forward
    )


def _resolve_scenario_horizon(
    scenario: StressScenario | MultiUnderlyingStressScenario,
    *,
    valuation_date: date | None,
    evaluated_at: datetime | None,
) -> tuple[date | None, datetime | None]:
    """Resolve the scenario horizon without losing intraday precision."""

    try:
        if evaluated_at is not None:
            return None, evaluated_at + scenario.horizon

        if scenario.seconds_forward != 0:
            raise ValueError(
                "Intraday scenario horizons require evaluated_at."
            )

        return _stressed_date(
            valuation_date,
            scenario.days_forward,
        ), None

    except OverflowError as exc:
        raise ValueError(
            "Scenario horizon exceeds supported datetime range."
        ) from exc

    except ValueError as exc:
        if evaluated_at is None and scenario.seconds_forward == 0:
            raise ValueError(
                "Scenario horizon exceeds supported date range."
            ) from exc
        raise


# ============================================================
# Single-underlying scenario valuation
# ============================================================

def _stress_leg(
    leg: OptionLeg,
    scenario: StressScenario,
    market_data: dict,
    valuation_date: date | None,
    evaluated_at: datetime | None = None,
) -> LegStressResult:
    """Reprice one option leg under a standard stress scenario."""

    key = _contract_key(leg)

    if key not in market_data:
        raise FinancialMarketDataError(
            f"Missing market data for option leg: {key}"
        )

    (
        current_spot,
        current_volatility,
        risk_free_rate,
        dividend_yield,
    ) = _validate_market_data(market_data[key], key)

    stressed_spot = _checked_stress_value(
        lambda: current_spot
        * (1.0 + scenario.underlying_change_pct / 100.0),
        "shocked spot",
    )

    stressed_volatility = _checked_stress_value(
        lambda: current_volatility + scenario.volatility_change,
        "shocked volatility",
    )

    if stressed_volatility <= 0:
        raise ValueError(
            f"Scenario produces nonpositive volatility for {key}."
        )

    stressed_date, stressed_at = _resolve_scenario_horizon(
        scenario,
        valuation_date=valuation_date,
        evaluated_at=evaluated_at,
    )

    return _build_leg_stress_result(
        leg=leg,
        current_spot=current_spot,
        current_volatility=current_volatility,
        stressed_spot=stressed_spot,
        stressed_volatility=stressed_volatility,
        risk_free_rate=risk_free_rate,
        dividend_yield=dividend_yield,
        valuation_date=valuation_date,
        stressed_date=stressed_date,
        evaluated_at=evaluated_at,
        stressed_at=stressed_at,
    )


# ============================================================
# Shared leg valuation
# ============================================================

def _build_expiration_diagnostics(
    leg: OptionLeg,
    *,
    evaluated_at: datetime | None,
    stressed_at: datetime | None,
) -> StressExpirationDiagnostics | None:
    """Describe the exact model expiration boundary."""

    if evaluated_at is None:
        return None

    if stressed_at is None:
        raise ValueError(
            "Fractional stress valuation requires stressed_at."
        )

    timing = leg.resolve_timing(
        evaluated_at=evaluated_at,
    )

    if timing.expired:
        raise FinancialExpirationError(
            "Option has reached its model expiration "
            "and requires reconciliation: "
            + _contract_key(leg)
        )

    remaining = max(
        0.0,
        (
            timing.valuation_expiry_at - stressed_at
        ).total_seconds(),
    )

    crossed = remaining == 0.0

    return StressExpirationDiagnostics(
        evaluated_at=evaluated_at,
        stressed_at=stressed_at,
        valuation_expiry_at=timing.valuation_expiry_at,
        current_remaining_seconds=timing.remaining_seconds,
        stressed_remaining_seconds=remaining,
        expiration_crossed=crossed,
        stressed_valuation_method=(
            "hypothetical_expiration_payoff"
            if crossed
            else "fractional_black_scholes"
        ),
    )


def _checked_stress_value(operation, description: str):
    """Reject arithmetic failures and nonfinite stress values."""

    try:
        value = operation()

        if not isfinite(value):
            raise FinancialNumericalError(
                f"Nonfinite stress {description}."
            )

        return value

    except (OverflowError, FloatingPointError, ZeroDivisionError) as exc:
        raise FinancialNumericalError(
            f"Numerical overflow in stress {description}."
        ) from exc


def _checked_stress_sum(values, description: str):
    """Preserve native summation with finite-value validation."""

    return checked_sum(
        values,
        f"stress {description}",
    )


def _build_leg_stress_result(
    *,
    leg: OptionLeg,
    current_spot: float,
    current_volatility: float,
    stressed_spot: float,
    stressed_volatility: float,
    risk_free_rate: float,
    dividend_yield: float,
    valuation_date: date | None,
    stressed_date: date | None,
    evaluated_at: datetime | None = None,
    stressed_at: datetime | None = None,
) -> LegStressResult:
    """Build a stress result from current and stressed market inputs."""

    key = _contract_key(leg)

    if stressed_spot <= 0 or not isfinite(stressed_spot):
        raise ValueError(
            f"Stressed spot must be positive: {key}"
        )

    if stressed_volatility <= 0 or not isfinite(stressed_volatility):
        raise ValueError(
            f"Stressed volatility must be finite and positive: {key}"
        )

    current_price = _option_price(
        leg,
        spot=current_spot,
        volatility=current_volatility,
        risk_free_rate=risk_free_rate,
        dividend_yield=dividend_yield,
        valuation_date=valuation_date,
        evaluated_at=evaluated_at,
    )

    stressed_price = _option_price(
        leg,
        spot=stressed_spot,
        volatility=stressed_volatility,
        risk_free_rate=risk_free_rate,
        dividend_yield=dividend_yield,
        valuation_date=stressed_date,
        evaluated_at=stressed_at,
        allow_expiration_payoff=True,
    )

    expiration_diagnostics = _build_expiration_diagnostics(
        leg,
        evaluated_at=evaluated_at,
        stressed_at=stressed_at,
    )

    contract_scale = leg.quantity * leg.multiplier

    direction = 1 if leg.side == "long" else -1

    current_value = _checked_stress_value(
        lambda: current_price * contract_scale * direction,
        "current leg value",
    )

    stressed_value = _checked_stress_value(
        lambda: stressed_price * contract_scale * direction,
        "stressed leg value",
    )

    return LegStressResult(
        underlying_symbol=leg.underlying_symbol,
        option_type=leg.option_type,
        side=leg.side,
        strike=leg.strike,
        expiration=leg.expiration,
        quantity=leg.quantity,
        multiplier=leg.multiplier,
        current_option_price=current_price,
        stressed_option_price=stressed_price,
        current_position_value=current_value,
        stressed_position_value=stressed_value,
        pnl_change=_checked_stress_value(
            lambda: stressed_value - current_value,
            "profit and loss",
        ),
        expiration_diagnostics=expiration_diagnostics,
    )


# ============================================================
# Position aggregation
# ============================================================

def _build_position_result(
    position,
    leg_results: tuple[LegStressResult, ...],
) -> PositionStressResult:

    current_value = _checked_stress_sum(
        (
            result.current_position_value
            for result in leg_results
        ),
        "current position value",
    )

    stressed_value = _checked_stress_sum(
        (
            result.stressed_position_value
            for result in leg_results
        ),
        "stressed position value",
    )

    return PositionStressResult(
        position_id=position.position_id,
        underlying_symbol=position.underlying_symbol,
        strategy=position.strategy,
        current_value=current_value,
        stressed_value=stressed_value,
        pnl_change=_checked_stress_value(
            lambda: stressed_value - current_value,
            "profit and loss",
        ),
        leg_results=leg_results,
    )


# ============================================================
# Existing portfolio stress API
# ============================================================

def stress_test_portfolio(
    portfolio: Portfolio,
    *,
    market_data: dict[str, dict],
    scenario: StressScenario,
    valuation_date: date | None = None,
    evaluated_at: datetime | None = None,
) -> PortfolioStressResult:
    """
    Reprice every option leg under a hypothetical market scenario.

    Market data is keyed by:

        SYMBOL|option_type|strike|expiration

    P/L change is measured relative to current theoretical value,
    not original trade entry price.

    Assumptions:
        - European Black-Scholes pricing before expiration.
        - Hypothetical intrinsic payoff for scenarios reaching expiration.
        - Fractional current valuation rejects expired contracts.
        - Scenario payoff is not confirmed settlement or assignment.
        - Whole-day horizons represent elapsed 24-hour periods.
        - Intraday horizons require a timezone-aware evaluated_at.
        - Days and seconds contribute to one elapsed duration.
        - Legacy date valuation remains transitional.
        - Constant absolute volatility changes across all legs.
        - No interest-rate or dividend-yield changes.
        - No transaction costs, slippage, or early assignment.
    """

    valuation_date, evaluated_at = _resolve_valuation_inputs(
        valuation_date,
        evaluated_at,
    )

    if not isinstance(portfolio, Portfolio):
        raise ValueError("A valid Portfolio object is required.")

    if not isinstance(scenario, StressScenario):
        raise ValueError("A valid StressScenario is required.")

    if not isinstance(market_data, dict):
        raise FinancialMarketDataError("Market data must be a dictionary.")

    _, scenario_stressed_at = _resolve_scenario_horizon(
        scenario,
        valuation_date=valuation_date,
        evaluated_at=evaluated_at,
    )

    position_results = []

    for position in portfolio.positions:
        leg_results = tuple(
            _stress_leg(
                leg,
                scenario,
                market_data,
                valuation_date,
                evaluated_at,
            )
            for leg in position.legs
        )

        position_results.append(
            _build_position_result(position, leg_results)
        )

    results = tuple(position_results)

    current_total = _checked_stress_sum(
        (result.current_value for result in results),
        "current portfolio value",
    )

    stressed_total = _checked_stress_sum(
        (result.stressed_value for result in results),
        "stressed portfolio value",
    )

    return PortfolioStressResult(
        scenario_name=scenario.name,
        position_count=len(results),
        current_value=current_total,
        stressed_value=stressed_total,
        pnl_change=_checked_stress_value(
            lambda: stressed_total - current_total,
            "portfolio profit and loss",
        ),
        position_results=results,
        evaluated_at=evaluated_at,
        stressed_at=scenario_stressed_at,
    )


# ============================================================
# Multi-underlying scenario valuation
# ============================================================

def _stress_leg_multi(
    leg: OptionLeg,
    underlying_stress: UnderlyingStress,
    scenario: MultiUnderlyingStressScenario,
    market_data: dict,
    valuation_date: date | None,
    evaluated_at: datetime | None = None,
) -> LegStressResult:
    """Reprice one option leg with its underlying-specific shock."""

    key = _contract_key(leg)

    if key not in market_data:
        raise FinancialMarketDataError(
            f"Missing market data for option leg: {key}"
        )

    (
        current_spot,
        current_volatility,
        risk_free_rate,
        dividend_yield,
    ) = _validate_market_data(market_data[key], key)

    stressed_spot = _checked_stress_value(
        lambda: current_spot
        * (1.0 + underlying_stress.underlying_change_pct / 100.0),
        "shocked spot",
    )

    stressed_volatility = _checked_stress_value(
        lambda: current_volatility + underlying_stress.volatility_change,
        "shocked volatility",
    )

    stressed_date, stressed_at = _resolve_scenario_horizon(
        scenario,
        valuation_date=valuation_date,
        evaluated_at=evaluated_at,
    )

    return _build_leg_stress_result(
        leg=leg,
        current_spot=current_spot,
        current_volatility=current_volatility,
        stressed_spot=stressed_spot,
        stressed_volatility=stressed_volatility,
        risk_free_rate=risk_free_rate,
        dividend_yield=dividend_yield,
        valuation_date=valuation_date,
        stressed_date=stressed_date,
        evaluated_at=evaluated_at,
        stressed_at=stressed_at,
    )


def stress_test_portfolio_multi(
    portfolio: Portfolio,
    *,
    market_data: dict[str, dict],
    scenario: MultiUnderlyingStressScenario,
    valuation_date: date | None = None,
    evaluated_at: datetime | None = None,
) -> MultiUnderlyingStressResult:
    """
    Stress-test a portfolio using independent shocks per underlying.

    Every underlying held in the portfolio must have a corresponding
    UnderlyingStress entry in the scenario.

    Market data remains keyed by:

        SYMBOL|option_type|strike|expiration

    Results include position-level and underlying-level P/L changes.

    The scenario does not model correlations or derive shocks from
    a statistical correlation matrix. Shocks are explicit inputs.

    Intraday horizons require a timezone-aware evaluated_at.
    """

    valuation_date, evaluated_at = _resolve_valuation_inputs(
        valuation_date,
        evaluated_at,
    )

    if not isinstance(portfolio, Portfolio):
        raise ValueError("A valid Portfolio object is required.")

    if not isinstance(scenario, MultiUnderlyingStressScenario):
        raise ValueError(
            "A valid MultiUnderlyingStressScenario is required."
        )

    if not isinstance(market_data, dict):
        raise FinancialMarketDataError("Market data must be a dictionary.")

    _, scenario_stressed_at = _resolve_scenario_horizon(
        scenario,
        valuation_date=valuation_date,
        evaluated_at=evaluated_at,
    )

    stress_by_symbol = {
        stress.underlying_symbol: stress
        for stress in scenario.underlying_stresses
    }

    portfolio_symbols = {
        position.underlying_symbol
        for position in portfolio.positions
    }

    missing_symbols = portfolio_symbols - set(stress_by_symbol)

    if missing_symbols:
        raise ValueError(
            "Missing stress definitions for underlyings: "
            + ", ".join(sorted(missing_symbols))
        )

    position_results = []

    for position in portfolio.positions:
        underlying_stress = stress_by_symbol[
            position.underlying_symbol
        ]

        leg_results = tuple(
            _stress_leg_multi(
                leg,
                underlying_stress,
                scenario,
                market_data,
                valuation_date,
                evaluated_at,
            )
            for leg in position.legs
        )

        position_results.append(
            _build_position_result(position, leg_results)
        )

    results = tuple(position_results)

    underlying_results = []

    for symbol in sorted(portfolio_symbols):
        matching_positions = [
            result
            for result in results
            if result.underlying_symbol == symbol
        ]

        current_value = _checked_stress_sum(
            (
                result.current_value
                for result in matching_positions
            ),
            "current underlying value",
        )

        stressed_value = _checked_stress_sum(
            (
                result.stressed_value
                for result in matching_positions
            ),
            "stressed underlying value",
        )

        underlying_results.append(
            UnderlyingStressResult(
                underlying_symbol=symbol,
                position_count=len(matching_positions),
                current_value=current_value,
                stressed_value=stressed_value,
                pnl_change=_checked_stress_value(
                lambda: stressed_value - current_value,
                "underlying profit and loss",
            ),
            )
        )

    current_total = _checked_stress_sum(
        (result.current_value for result in results),
        "current portfolio value",
    )

    stressed_total = _checked_stress_sum(
        (result.stressed_value for result in results),
        "stressed portfolio value",
    )

    return MultiUnderlyingStressResult(
        scenario_name=scenario.name,
        position_count=len(results),
        current_value=current_total,
        stressed_value=stressed_total,
        pnl_change=_checked_stress_value(
            lambda: stressed_total - current_total,
            "portfolio profit and loss",
        ),
        underlying_results=tuple(underlying_results),
        position_results=results,
        evaluated_at=evaluated_at,
        stressed_at=scenario_stressed_at,
    )


# ============================================================
# Default stress scenarios
# ============================================================

DEFAULT_STRESS_SCENARIOS = (
    StressScenario("bullish", 5.0, -0.10),
    StressScenario("mild_bullish", 2.0, -0.05),
    StressScenario("neutral", 0.0, 0.0),
    StressScenario("mild_bearish", -2.0, 0.05),
    StressScenario("bearish", -5.0, 0.10),
    StressScenario("severe_selloff", -10.0, 0.20),
    StressScenario("extreme_selloff", -20.0, 0.30),
)
