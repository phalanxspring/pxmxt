
from dataclasses import dataclass
from datetime import date
from math import isfinite

from app.market_time import exchange_date
from app.analytics.portfolio import (
    Portfolio,
    PortfolioGreeks,
    PortfolioExposure,
    calculate_portfolio_greeks,
    portfolio_exposure,
)
from app.analytics.risk import (
    PortfolioRisk,
    assess_portfolio_risk,
)
from app.analytics.concentration import (
    PortfolioConcentration,
    analyze_portfolio_concentration,
)
from app.analytics.stress import (
    StressScenario,
    MultiUnderlyingStressScenario,
)
from app.analytics.scenario_comparison import (
    ScenarioComparisonResult,
    compare_stress_scenarios,
)


@dataclass(frozen=True)
class RiskLimitConfig:
    """Configurable portfolio-wide risk limits."""

    max_total_max_loss: float | None = None
    max_total_capital_at_risk: float | None = None
    max_buying_power_requirement: float | None = None

    max_abs_delta: float | None = None
    max_abs_gamma: float | None = None
    max_abs_vega: float | None = None
    max_abs_rho: float | None = None

    max_underlying_risk_pct: float = 35.0
    max_position_risk_pct: float = 25.0

    max_stress_loss: float | None = None

    warning_threshold_pct: float = 80.0

    def __post_init__(self):
        optional_limits = (
            ("Maximum total loss", self.max_total_max_loss),
            (
                "Maximum capital at risk",
                self.max_total_capital_at_risk,
            ),
            (
                "Maximum buying power requirement",
                self.max_buying_power_requirement,
            ),
            ("Maximum absolute delta", self.max_abs_delta),
            ("Maximum absolute gamma", self.max_abs_gamma),
            ("Maximum absolute vega", self.max_abs_vega),
            ("Maximum absolute rho", self.max_abs_rho),
            ("Maximum stress loss", self.max_stress_loss),
        )

        for name, value in optional_limits:
            if value is None:
                continue

            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not isfinite(value)
                or value < 0.0
            ):
                raise ValueError(
                    f"{name} must be a finite nonnegative number."
                )

        for name, value in (
            (
                "Maximum underlying risk percentage",
                self.max_underlying_risk_pct,
            ),
            (
                "Maximum position risk percentage",
                self.max_position_risk_pct,
            ),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not isfinite(value)
                or not 0.0 <= value <= 100.0
            ):
                raise ValueError(
                    f"{name} must be between 0 and 100."
                )

        if (
            isinstance(self.warning_threshold_pct, bool)
            or not isinstance(
                self.warning_threshold_pct,
                (int, float),
            )
            or not isfinite(self.warning_threshold_pct)
            or not 0.0 < self.warning_threshold_pct <= 100.0
        ):
            raise ValueError(
                "Warning threshold must be greater than 0 "
                "and no greater than 100."
            )


@dataclass(frozen=True)
class RiskCheck:
    """Result of evaluating one portfolio risk condition."""

    metric: str
    status: str
    observed: float | None
    limit: float | None
    unit: str
    message: str


@dataclass(frozen=True)
class PortfolioRiskReport:
    """Consolidated quantitative portfolio risk report."""

    valuation_date: date
    overall_status: str

    portfolio_risk: PortfolioRisk
    portfolio_greeks: PortfolioGreeks
    portfolio_exposure: tuple[PortfolioExposure, ...]
    concentration: PortfolioConcentration

    scenario_comparison: ScenarioComparisonResult | None

    checks: tuple[RiskCheck, ...]


def _evaluate_limit(
    *,
    metric: str,
    observed: float,
    limit: float,
    unit: str,
    warning_threshold_pct: float,
) -> RiskCheck:
    """Evaluate a metric against a configured hard limit."""

    if observed > limit:
        status = "BREACH"
        message = (
            f"{metric} is {observed:.2f} {unit}, "
            f"exceeding the limit of {limit:.2f} {unit}."
        )
    elif (
        limit > 0.0
        and observed >= limit * warning_threshold_pct / 100.0
    ):
        status = "WARNING"
        message = (
            f"{metric} is approaching its limit: "
            f"{observed:.2f} of {limit:.2f} {unit}."
        )
    else:
        status = "PASS"
        message = (
            f"{metric} is within its configured limit."
        )

    return RiskCheck(
        metric=metric,
        status=status,
        observed=observed,
        limit=limit,
        unit=unit,
        message=message,
    )


def _evaluate_optional_limit(
    checks: list[RiskCheck],
    *,
    metric: str,
    observed: float | None,
    limit: float | None,
    unit: str,
    warning_threshold_pct: float,
):
    """Evaluate a configured limit when the metric is available."""

    if limit is None:
        return

    if observed is None:
        checks.append(
            RiskCheck(
                metric=metric,
                status="BREACH",
                observed=None,
                limit=limit,
                unit=unit,
                message=(
                    f"{metric} cannot be quantified. "
                    "The configured limit cannot be verified."
                ),
            )
        )
        return

    checks.append(
        _evaluate_limit(
            metric=metric,
            observed=observed,
            limit=limit,
            unit=unit,
            warning_threshold_pct=warning_threshold_pct,
        )
    )


def build_portfolio_risk_report(
    portfolio: Portfolio,
    *,
    market_data: dict[str, dict],
    limits: RiskLimitConfig | None = None,
    stress_scenarios: tuple[
        StressScenario | MultiUnderlyingStressScenario, ...
    ] = (),
    valuation_date: date | None = None,
) -> PortfolioRiskReport:
    """
    Build a consolidated quantitative portfolio risk report.

    Combines:
        - Position maximum loss and buying power.
        - Portfolio Greeks.
        - Underlying contract exposure.
        - Defined-risk concentration.
        - Optional multi-scenario stress testing.
        - Configurable risk-limit checks.

    Unlimited or unquantified position risk is always a hard breach.

    Stress losses are measured relative to current theoretical
    market value, not original trade entry cost.

    This report is analytical only. It does not authorize or
    execute orders.
    """

    if not isinstance(portfolio, Portfolio):
        raise ValueError("A valid Portfolio object is required.")

    if not isinstance(market_data, dict):
        raise ValueError("Market data must be a dictionary.")

    if limits is None:
        limits = RiskLimitConfig()

    if not isinstance(limits, RiskLimitConfig):
        raise ValueError("A valid RiskLimitConfig is required.")

    if (
        not isinstance(stress_scenarios, tuple)
        or any(
            not isinstance(
                scenario,
                (StressScenario, MultiUnderlyingStressScenario),
            )
            for scenario in stress_scenarios
        )
    ):
        raise ValueError(
            "Stress scenarios must be a tuple of supported scenarios."
        )

    if valuation_date is None:
        valuation_date = exchange_date()

    if (
        not isinstance(valuation_date, date)
        or isinstance(valuation_date, __import__("datetime").datetime)
    ):
        raise ValueError("Valuation date must be a date.")

    portfolio_risk = assess_portfolio_risk(portfolio)

    greeks = calculate_portfolio_greeks(
        portfolio,
        market_data=market_data,
        valuation_date=valuation_date,
    )

    exposures = tuple(portfolio_exposure(portfolio))

    concentration = analyze_portfolio_concentration(
        portfolio,
        max_underlying_risk_pct=100.0,
        max_position_risk_pct=100.0,
    )

    scenario_comparison = None

    if stress_scenarios:
        scenario_comparison = compare_stress_scenarios(
            portfolio,
            market_data=market_data,
            scenarios=stress_scenarios,
            valuation_date=valuation_date,
        )

    checks = []

    unlimited_positions = sum(
        risk.max_loss is None
        for risk in portfolio_risk.position_risks
    )

    if unlimited_positions:
        checks.append(
            RiskCheck(
                metric="Unlimited or unquantified position risk",
                status="BREACH",
                observed=float(unlimited_positions),
                limit=0.0,
                unit="positions",
                message=(
                    f"{unlimited_positions} position(s) have "
                    "unlimited or unquantified maximum loss."
                ),
            )
        )
    else:
        checks.append(
            RiskCheck(
                metric="Unlimited or unquantified position risk",
                status="PASS",
                observed=0.0,
                limit=0.0,
                unit="positions",
                message="All position maximum losses are quantified.",
            )
        )

    warning_pct = limits.warning_threshold_pct

    _evaluate_optional_limit(
        checks,
        metric="Total maximum loss",
        observed=portfolio_risk.total_max_loss,
        limit=limits.max_total_max_loss,
        unit="USD",
        warning_threshold_pct=warning_pct,
    )

    _evaluate_optional_limit(
        checks,
        metric="Total capital at risk",
        observed=portfolio_risk.total_capital_at_risk,
        limit=limits.max_total_capital_at_risk,
        unit="USD",
        warning_threshold_pct=warning_pct,
    )

    _evaluate_optional_limit(
        checks,
        metric="Buying power requirement",
        observed=portfolio_risk.total_buying_power_requirement,
        limit=limits.max_buying_power_requirement,
        unit="USD",
        warning_threshold_pct=warning_pct,
    )

    greek_limits = (
        ("Absolute delta", greeks.delta, limits.max_abs_delta),
        ("Absolute gamma", greeks.gamma, limits.max_abs_gamma),
        ("Absolute vega", greeks.vega, limits.max_abs_vega),
        ("Absolute rho", greeks.rho, limits.max_abs_rho),
    )

    for metric, observed, limit in greek_limits:
        _evaluate_optional_limit(
            checks,
            metric=metric,
            observed=abs(observed),
            limit=limit,
            unit="absolute Greek units",
            warning_threshold_pct=warning_pct,
        )

    for entry in concentration.underlying_concentrations:
        share = entry.share_of_defined_risk_pct

        if share is None:
            continue

        checks.append(
            _evaluate_limit(
                metric=(
                    f"{entry.underlying_symbol} defined-risk "
                    "concentration"
                ),
                observed=share,
                limit=limits.max_underlying_risk_pct,
                unit="%",
                warning_threshold_pct=warning_pct,
            )
        )

    for entry in concentration.position_concentrations:
        share = entry.share_of_defined_risk_pct

        if share is None:
            continue

        checks.append(
            _evaluate_limit(
                metric=(
                    f"Position {entry.position_id} "
                    "defined-risk concentration"
                ),
                observed=share,
                limit=limits.max_position_risk_pct,
                unit="%",
                warning_threshold_pct=warning_pct,
            )
        )

    if scenario_comparison is not None:
        for entry in scenario_comparison.comparisons:
            stress_loss = max(0.0, -entry.pnl_change)

            _evaluate_optional_limit(
                checks,
                metric=f"Stress loss: {entry.scenario_name}",
                observed=stress_loss,
                limit=limits.max_stress_loss,
                unit="USD",
                warning_threshold_pct=warning_pct,
            )

    statuses = {check.status for check in checks}

    if "BREACH" in statuses:
        overall_status = "BREACH"
    elif "WARNING" in statuses:
        overall_status = "WARNING"
    else:
        overall_status = "PASS"

    return PortfolioRiskReport(
        valuation_date=valuation_date,
        overall_status=overall_status,
        portfolio_risk=portfolio_risk,
        portfolio_greeks=greeks,
        portfolio_exposure=exposures,
        concentration=concentration,
        scenario_comparison=scenario_comparison,
        checks=tuple(checks),
    )
