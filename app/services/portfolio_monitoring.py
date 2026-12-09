"""Coordinate portfolio valuation, monitoring, and persistence."""

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.analytics.exceptions import (
    FinancialMarketDataError,
    FinancialContractMetadataError,
    FinancialExpirationError,
    FinancialNumericalError,
)
from app.analytics.portfolio import Portfolio
from app.analytics.portfolio_expiration import (
    ExpirationThresholds,
    assess_portfolio_expiration,
)
from app.analytics.portfolio_risk_report import (
    RiskLimitConfig,
    build_portfolio_risk_report,
)
from app.analytics.stress import (
    StressScenario,
    MultiUnderlyingStressScenario,
)
from app.data.product_policy import ProductPolicyError
from app.expiration_time import ExpirationTimeError
from app.market_calendar import MarketCalendarError
from app.monitoring.models import PortfolioMonitoringResult
from app.monitoring.orchestration import (
    build_unified_monitoring_result,
)
from app.database.services.monitoring import (
    MonitoringCycleResult,
    save_monitoring_cycle,
)


_RECOVERABLE_FAILURES = (
    FinancialMarketDataError,
    FinancialContractMetadataError,
    FinancialExpirationError,
    FinancialNumericalError,
    ProductPolicyError,
    ExpirationTimeError,
    MarketCalendarError,
)


def _financial_failure_reason(error: Exception) -> str:
    """Return sanitized diagnostics without exposing source data."""

    if isinstance(error, FinancialMarketDataError):
        return "Financial market data unavailable or invalid."

    if isinstance(error, FinancialContractMetadataError):
        return "Financial contract metadata unavailable."

    if isinstance(error, FinancialExpirationError):
        return (
            "Financial valuation requires expiration reconciliation."
        )

    if isinstance(error, FinancialNumericalError):
        return "Financial valuation exceeded supported numerical limits."

    if isinstance(error, ProductPolicyError):
        return "Contract is outside the supported valuation model."

    if isinstance(error, ExpirationTimeError):
        return "Financial expiration timing could not be resolved."

    if isinstance(error, MarketCalendarError):
        return "Financial valuation market calendar unavailable."

    raise TypeError("Unsupported recoverable financial failure.")


def _validate_evaluation_inputs(
    portfolio: Portfolio,
    *,
    evaluated_at: datetime,
    limits: RiskLimitConfig | None,
    expiration_thresholds: ExpirationThresholds | None,
    stress_scenarios: tuple[
        StressScenario | MultiUnderlyingStressScenario, ...
    ],
) -> datetime:
    """Validate configuration before attempting financial valuation."""

    if not isinstance(portfolio, Portfolio):
        raise ValueError("A valid Portfolio object is required.")

    if (
        not isinstance(evaluated_at, datetime)
        or evaluated_at.utcoffset() is None
    ):
        raise ValueError(
            "Evaluation timestamp must include a timezone."
        )

    evaluated_at = evaluated_at.astimezone(timezone.utc)

    if limits is not None and not isinstance(
        limits, RiskLimitConfig
    ):
        raise ValueError("A valid RiskLimitConfig is required.")

    if expiration_thresholds is not None and not isinstance(
        expiration_thresholds, ExpirationThresholds
    ):
        raise ValueError(
            "Valid ExpirationThresholds are required."
        )

    if not isinstance(stress_scenarios, tuple) or any(
        not isinstance(
            scenario,
            (StressScenario, MultiUnderlyingStressScenario),
        )
        for scenario in stress_scenarios
    ):
        raise ValueError(
            "Stress scenarios must be a tuple of supported scenarios."
        )

    names = tuple(
        scenario.name for scenario in stress_scenarios
    )

    if len(names) != len(set(names)):
        raise ValueError("Stress scenario names must be unique.")

    for scenario in stress_scenarios:
        try:
            evaluated_at + scenario.horizon
        except OverflowError as exc:
            raise ValueError(
                "Scenario horizon exceeds supported datetime range."
            ) from exc

    return evaluated_at


def evaluate_portfolio_monitoring(
    portfolio: Portfolio,
    *,
    market_data: dict,
    evaluated_at: datetime,
    limits: RiskLimitConfig | None = None,
    expiration_thresholds: ExpirationThresholds | None = None,
    stress_scenarios: tuple[
        StressScenario | MultiUnderlyingStressScenario, ...
    ] = (),
) -> PortfolioMonitoringResult:
    """Evaluate financial and expiration monitoring without persistence.

    Expiration assessment remains independent of recoverable financial
    valuation failures. Unexpected exceptions propagate to the caller.

    The caller must supply a stable portfolio and market-data snapshot
    for the duration of evaluation.
    """

    evaluated_at = _validate_evaluation_inputs(
        portfolio,
        evaluated_at=evaluated_at,
        limits=limits,
        expiration_thresholds=expiration_thresholds,
        stress_scenarios=stress_scenarios,
    )

    expiration_assessment = assess_portfolio_expiration(
        portfolio,
        evaluated_at=evaluated_at,
        thresholds=expiration_thresholds,
    )

    risk_report = None
    financial_unavailable_reason = None

    try:
        risk_report = build_portfolio_risk_report(
            portfolio,
            market_data=market_data,
            limits=limits,
            stress_scenarios=stress_scenarios,
            evaluated_at=evaluated_at,
        )

    except _RECOVERABLE_FAILURES as exc:
        financial_unavailable_reason = (
            _financial_failure_reason(exc)
        )

    return build_unified_monitoring_result(
        evaluated_at=evaluated_at,
        expiration_assessment=expiration_assessment,
        risk_report=risk_report,
        financial_unavailable_reason=financial_unavailable_reason,
    )


def run_portfolio_monitoring_cycle(
    session: Session,
    portfolio: Portfolio,
    *,
    market_data: dict,
    evaluated_at: datetime,
    limits: RiskLimitConfig | None = None,
    expiration_thresholds: ExpirationThresholds | None = None,
    stress_scenarios: tuple[
        StressScenario | MultiUnderlyingStressScenario, ...
    ] = (),
) -> MonitoringCycleResult:
    """Evaluate and atomically persist one monitoring cycle.

    Analytical evaluation precedes database transaction acquisition.
    The persistence service owns transaction and lifecycle management.
    """

    if not isinstance(session, Session):
        raise TypeError("A valid SQLAlchemy Session is required.")

    if session.in_transaction():
        raise ValueError(
            "Monitoring requires a session without an active transaction."
        )

    result = evaluate_portfolio_monitoring(
        portfolio,
        market_data=market_data,
        evaluated_at=evaluated_at,
        limits=limits,
        expiration_thresholds=expiration_thresholds,
        stress_scenarios=stress_scenarios,
    )

    return save_monitoring_cycle(session, result)
