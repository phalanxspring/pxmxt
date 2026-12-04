
from dataclasses import dataclass
from datetime import date
from math import isfinite

from app.analytics.portfolio import (
    Portfolio,
    OptionLeg,
)
from app.analytics.pricing import black_scholes


@dataclass(frozen=True)
class StressScenario:
    """Hypothetical market conditions for portfolio stress testing."""

    name: str
    underlying_change_pct: float
    volatility_change: float
    days_forward: int = 0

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

        if (
            not isinstance(self.days_forward, int)
            or isinstance(self.days_forward, bool)
            or self.days_forward < 0
        ):
            raise ValueError(
                "Days forward must be a nonnegative integer."
            )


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


@dataclass(frozen=True)
class PortfolioStressResult:
    """Aggregated stress result for an entire portfolio."""

    scenario_name: str
    position_count: int
    current_value: float
    stressed_value: float
    pnl_change: float
    position_results: tuple[PositionStressResult, ...]


def _validate_market_data(
    data: dict,
    key: str,
) -> tuple[float, float, float, float]:
    """Validate and extract option valuation inputs."""

    if not isinstance(data, dict):
        raise ValueError(f"Invalid market data for option leg: {key}")

    try:
        spot = data["spot"]
        volatility = data["volatility"]
        risk_free_rate = data.get("risk_free_rate", 0.0)
        dividend_yield = data.get("dividend_yield", 0.0)
    except (KeyError, AttributeError) as exc:
        raise ValueError(
            f"Missing market data for option leg: {key}"
        ) from exc

    values = (
        spot,
        volatility,
        risk_free_rate,
        dividend_yield,
    )

    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not isfinite(value)
        for value in values
    ):
        raise ValueError(
            f"Market data must contain finite numeric values: {key}"
        )

    if spot <= 0 or volatility <= 0:
        raise ValueError(
            f"Spot and volatility must be positive: {key}"
        )

    return (
        float(spot),
        float(volatility),
        float(risk_free_rate),
        float(dividend_yield),
    )


def _contract_key(leg: OptionLeg) -> str:
    return (
        f"{leg.underlying_symbol}|"
        f"{leg.option_type}|"
        f"{leg.strike}|"
        f"{leg.expiration.isoformat()}"
    )


def _option_price(
    leg: OptionLeg,
    *,
    spot: float,
    volatility: float,
    risk_free_rate: float,
    dividend_yield: float,
    valuation_date: date,
) -> float:
    """Calculate theoretical option value at a valuation date."""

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


def _stress_leg(
    leg: OptionLeg,
    scenario: StressScenario,
    market_data: dict,
    valuation_date: date,
) -> LegStressResult:
    """Reprice one option leg under a stress scenario."""

    key = _contract_key(leg)

    if key not in market_data:
        raise ValueError(
            f"Missing market data for option leg: {key}"
        )

    (
        current_spot,
        current_volatility,
        risk_free_rate,
        dividend_yield,
    ) = _validate_market_data(market_data[key], key)

    stressed_spot = (
        current_spot
        * (1.0 + scenario.underlying_change_pct / 100.0)
    )

    stressed_volatility = (
        current_volatility + scenario.volatility_change
    )

    if stressed_volatility <= 0:
        raise ValueError(
            f"Scenario produces nonpositive volatility for {key}."
        )

    stressed_date = (
        valuation_date
        if scenario.days_forward == 0
        else date.fromordinal(
            valuation_date.toordinal() + scenario.days_forward
        )
    )

    current_price = _option_price(
        leg,
        spot=current_spot,
        volatility=current_volatility,
        risk_free_rate=risk_free_rate,
        dividend_yield=dividend_yield,
        valuation_date=valuation_date,
    )

    stressed_price = _option_price(
        leg,
        spot=stressed_spot,
        volatility=stressed_volatility,
        risk_free_rate=risk_free_rate,
        dividend_yield=dividend_yield,
        valuation_date=stressed_date,
    )

    contract_scale = leg.quantity * leg.multiplier

    direction = 1 if leg.side == "long" else -1

    current_value = (
        current_price * contract_scale * direction
    )

    stressed_value = (
        stressed_price * contract_scale * direction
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
        pnl_change=stressed_value - current_value,
    )


def stress_test_portfolio(
    portfolio: Portfolio,
    *,
    market_data: dict[str, dict],
    scenario: StressScenario,
    valuation_date: date | None = None,
) -> PortfolioStressResult:
    """
    Reprice every option leg under a hypothetical market scenario.

    Market data is keyed by:

        SYMBOL|option_type|strike|expiration

    Each entry contains:

        spot
        volatility
        risk_free_rate (optional)
        dividend_yield (optional)

    P/L change is measured relative to the current theoretical
    value, not the original trade entry price.

    Assumptions:
        - European Black-Scholes pricing before expiration.
        - Intrinsic value at or after expiration.
        - Constant absolute volatility changes across all legs.
        - No changes to interest rates or dividend yields.
        - No transaction costs, slippage, or early assignment.
    """

    if valuation_date is None:
        valuation_date = date.today()

    if not isinstance(valuation_date, date):
        raise ValueError("Valuation date must be a date.")

    if not isinstance(portfolio, Portfolio):
        raise ValueError("A valid Portfolio object is required.")

    if not isinstance(scenario, StressScenario):
        raise ValueError("A valid StressScenario is required.")

    if not isinstance(market_data, dict):
        raise ValueError("Market data must be a dictionary.")

    position_results = []

    for position in portfolio.positions:
        leg_results = tuple(
            _stress_leg(
                leg,
                scenario,
                market_data,
                valuation_date,
            )
            for leg in position.legs
        )

        current_value = sum(
            result.current_position_value
            for result in leg_results
        )

        stressed_value = sum(
            result.stressed_position_value
            for result in leg_results
        )

        position_results.append(
            PositionStressResult(
                position_id=position.position_id,
                underlying_symbol=position.underlying_symbol,
                strategy=position.strategy,
                current_value=current_value,
                stressed_value=stressed_value,
                pnl_change=stressed_value - current_value,
                leg_results=leg_results,
            )
        )

    results = tuple(position_results)

    current_total = sum(
        result.current_value for result in results
    )

    stressed_total = sum(
        result.stressed_value for result in results
    )

    return PortfolioStressResult(
        scenario_name=scenario.name,
        position_count=len(results),
        current_value=current_total,
        stressed_value=stressed_total,
        pnl_change=stressed_total - current_total,
        position_results=results,
    )


DEFAULT_STRESS_SCENARIOS = (
    StressScenario("bullish", 5.0, -0.10),
    StressScenario("mild_bullish", 2.0, -0.05),
    StressScenario("neutral", 0.0, 0.0),
    StressScenario("mild_bearish", -2.0, 0.05),
    StressScenario("bearish", -5.0, 0.10),
    StressScenario("severe_selloff", -10.0, 0.20),
    StressScenario("extreme_selloff", -20.0, 0.30),
)
