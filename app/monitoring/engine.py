
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from app.analytics.portfolio_risk_report import PortfolioRiskReport
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)


def _severity_for_status(status: str) -> AlertSeverity | None:
    normalized = status.strip().upper()

    if normalized == "BREACH":
        return AlertSeverity.CRITICAL

    if normalized == "WARNING":
        return AlertSeverity.WARNING

    if normalized == "PASS":
        return None

    raise ValueError(f"Unsupported risk-check status: {status}")


def _category_for_metric(metric: str) -> AlertCategory:
    normalized = metric.lower()

    if "concentration" in normalized:
        return AlertCategory.CONCENTRATION

    if "stress" in normalized:
        return AlertCategory.STRESS

    if any(
        greek in normalized
        for greek in ("delta", "gamma", "theta", "vega", "rho")
    ):
        return AlertCategory.GREEK_EXPOSURE

    return AlertCategory.RISK_LIMIT


def monitor_portfolio_risk(
    report: PortfolioRiskReport,
    *,
    evaluated_at: datetime | None = None,
) -> PortfolioMonitoringResult:
    """
    Convert portfolio risk report checks into monitoring alerts.

    BREACH checks become critical alerts.
    WARNING checks become warning alerts.
    PASS checks do not generate alerts.

    This function does not calculate risk or execute trades.
    """
    if not isinstance(report, PortfolioRiskReport):
        raise TypeError("report must be a PortfolioRiskReport")

    timestamp = evaluated_at or datetime.now(timezone.utc)

    if timestamp.tzinfo is None:
        raise ValueError("evaluated_at must be timezone-aware")

    alerts: list[PortfolioAlert] = []

    for check in report.checks:
        severity = _severity_for_status(check.status)

        if severity is None:
            continue

        category = _category_for_metric(check.metric)

        observed = (
            float(check.observed)
            if check.observed is not None
            else None
        )

        threshold = (
            float(check.limit)
            if check.limit is not None
            else None
        )

        message = (
            f"{check.metric}: {check.message} "
            f"(observed={observed}, limit={threshold} {check.unit})"
        )

        alerts.append(
            PortfolioAlert(
                alert_id=str(uuid4()),
                category=category,
                severity=severity,
                metric=check.metric,
                message=message,
                observed_value=observed,
                threshold_value=threshold,
                created_at=timestamp,
            )
        )

    alerts.sort(
        key=lambda alert: (
            {
                AlertSeverity.CRITICAL: 0,
                AlertSeverity.WARNING: 1,
                AlertSeverity.INFO: 2,
            }[alert.severity],
            alert.category.value,
            alert.metric,
        )
    )

    return PortfolioMonitoringResult(
        evaluated_at=timestamp,
        alert_count=len(alerts),
        critical_count=sum(
            alert.severity == AlertSeverity.CRITICAL
            for alert in alerts
        ),
        warning_count=sum(
            alert.severity == AlertSeverity.WARNING
            for alert in alerts
        ),
        info_count=sum(
            alert.severity == AlertSeverity.INFO
            for alert in alerts
        ),
        alerts=tuple(alerts),
    )
