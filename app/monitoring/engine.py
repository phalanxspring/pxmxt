
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from app.analytics.portfolio_risk_report import PortfolioRiskReport
from app.monitoring.time import normalize_utc_timestamp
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

    Portfolio, underlying and position identities are
    preserved independently.

    Duplicate risk-check identities are rejected.

    Fractional-time reports retain their original evaluation
    instant. An explicit timestamp must represent the same instant.
    Legacy date-based reports may supply a monitoring timestamp
    or use the current UTC time.

    This function does not calculate risk or execute trades.
    """
    if not isinstance(report, PortfolioRiskReport):
        raise TypeError("report must be a PortfolioRiskReport")

    report_timestamp = (
        normalize_utc_timestamp(
            report.evaluated_at,
            field_name="report.evaluated_at",
        )
        if report.evaluated_at is not None
        else None
    )

    if evaluated_at is not None:
        timestamp = normalize_utc_timestamp(
            evaluated_at,
            field_name="evaluated_at",
        )

        if (
            report_timestamp is not None
            and timestamp != report_timestamp
        ):
            raise ValueError(
                "Monitoring timestamp does not match "
                "risk report evaluated_at."
            )

    elif report_timestamp is not None:
        timestamp = report_timestamp

    else:
        timestamp = datetime.now(timezone.utc)

    alerts: list[PortfolioAlert] = []
    seen_identities: set[tuple[str, str, str]] = set()

    for check in report.checks:
        identity = check.identity

        if identity in seen_identities:
            raise ValueError(
                f"Duplicate risk-check identity: {identity!r}"
            )

        seen_identities.add(identity)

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

        scope_parts = []

        if check.underlying_symbol is not None:
            scope_parts.append(
                f"underlying={check.underlying_symbol}"
            )

        if check.position_id is not None:
            scope_parts.append(
                f"position={check.position_id}"
            )

        scope_prefix = (
            f"[{', '.join(scope_parts)}] "
            if scope_parts
            else ""
        )

        message = (
            f"{scope_prefix}{check.metric}: {check.message} "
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
                underlying_symbol=check.underlying_symbol,
                position_id=check.position_id,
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
            alert.underlying_symbol or "",
            alert.position_id or "",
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
