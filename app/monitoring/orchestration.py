"""Completeness-aware financial and expiration monitoring."""

from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite
from uuid import uuid4

from app.analytics.portfolio_expiration import (
    PortfolioExpirationAssessment,
)
from app.analytics.portfolio_risk_report import (
    PortfolioRiskReport,
    RiskObservationState,
)
from app.monitoring.completeness import (
    AlertEvaluationEvidence,
    EvaluationState,
    MonitoringCompleteness,
)
from app.monitoring.engine import (
    _category_for_metric,
    _severity_for_status,
    monitor_portfolio_risk,
)
from app.monitoring.expiration import (
    generate_expiration_alerts,
)
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)


def _utc_timestamp(value: datetime) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError("evaluated_at must be a datetime")

    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("evaluated_at must be timezone-aware")

    return value.astimezone(timezone.utc)


def _alert_identity(alert):
    return (
        alert.category.value,
        alert.metric,
        alert.underlying_symbol or "",
        alert.position_id or "",
    )


def _finite_observation(value) -> bool:
    if isinstance(value, bool):
        return False

    if not isinstance(value, (int, float)):
        return False

    try:
        return isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


def _financial_evidence(
    report: PortfolioRiskReport,
) -> tuple[AlertEvaluationEvidence, ...]:
    evidence = []

    expected_identities = (
        frozenset(report.check_manifest.expected_identities)
        if report.check_manifest is not None
        else frozenset()
    )

    for check in report.checks:
        key = (
            _category_for_metric(check.metric).value,
            check.metric,
            check.underlying_symbol or "",
            check.position_id or "",
        )

        severity = _severity_for_status(check.status)

        # Only independently expected identities can establish
        # successful evaluation or financial clearance.
        # Unexpected alerts remain visible through the financial
        # monitoring engine, but cannot authorize improvement.
        if check.identity not in expected_identities:
            evidence.append(
                AlertEvaluationEvidence(
                    alert_key=key,
                    state=EvaluationState.NOT_EVALUATED,
                    diagnostic=(
                        "Financial risk-check manifest unavailable."
                        if report.check_manifest is None
                        else "Financial risk-check identity was not expected."
                    ),
                )
            )
            continue

        if (
            check.effective_observation_state
            == RiskObservationState.STRUCTURALLY_UNBOUNDED
        ):
            evidence.append(
                AlertEvaluationEvidence(
                    alert_key=key,
                    state=EvaluationState.EVALUATED,
                    diagnostic=(
                        "Financial risk is structurally unbounded."
                    ),
                    condition_cleared=False,
                )
            )
            continue

        if (
            check.effective_observation_state
            != RiskObservationState.QUANTIFIED
            or not _finite_observation(check.observed)
        ):
            evidence.append(
                AlertEvaluationEvidence(
                    alert_key=key,
                    state=EvaluationState.UNAVAILABLE,
                    diagnostic=(
                        "Financial risk observation is unavailable "
                        "or nonfinite."
                    ),
                )
            )
            continue

        cleared = severity is None

        evidence.append(
            AlertEvaluationEvidence(
                alert_key=key,
                state=EvaluationState.EVALUATED,
                diagnostic=(
                    "Financial risk check passed."
                    if cleared
                    else "Financial risk condition evaluated."
                ),
                condition_cleared=cleared,
            )
        )

    return tuple(evidence)


def _expiration_evidence(
    assessment: PortfolioExpirationAssessment,
    alerts,
) -> tuple[AlertEvaluationEvidence, ...]:
    evidence = []
    alert_keys = {
        _alert_identity(alert)
        for alert in alerts
    }

    for position in assessment.positions:
        complete = position.unavailable_leg_count == 0

        def key(metric):
            return (
                AlertCategory.EXPIRATION.value,
                metric,
                position.underlying_symbol,
                position.position_id,
            )

        proximity_key = key("Expiration proximity")
        reconciliation_key = key(
            "Expiration reconciliation required"
        )
        unavailable_key = key(
            "Expiration timing unavailable"
        )

        if complete:
            proximity_cleared = (
                proximity_key not in alert_keys
            )

            evidence.append(
                AlertEvaluationEvidence(
                    alert_key=proximity_key,
                    state=EvaluationState.EVALUATED,
                    diagnostic=(
                        "No leg remains within the modeled "
                        "expiration proximity thresholds."
                        if proximity_cleared
                        else "All leg expiration timings evaluated."
                    ),
                    condition_cleared=proximity_cleared,
                )
            )
        else:
            evidence.append(
                AlertEvaluationEvidence(
                    alert_key=proximity_key,
                    state=EvaluationState.UNAVAILABLE,
                    diagnostic=(
                        "Incomplete leg timing prevents a "
                        "complete proximity assessment."
                    ),
                )
            )

        if complete and position.reconciliation_leg_count:
            evidence.append(
                AlertEvaluationEvidence(
                    alert_key=reconciliation_key,
                    state=EvaluationState.EVALUATED,
                    diagnostic=(
                        "Modeled expiration cutoff reached. "
                        "Broker reconciliation remains required."
                    ),
                )
            )
        elif not complete:
            evidence.append(
                AlertEvaluationEvidence(
                    alert_key=reconciliation_key,
                    state=EvaluationState.UNAVAILABLE,
                    diagnostic=(
                        "Incomplete leg timing prevents a "
                        "complete reconciliation assessment."
                    ),
                )
            )
        else:
            evidence.append(
                AlertEvaluationEvidence(
                    alert_key=reconciliation_key,
                    state=EvaluationState.NOT_EVALUATED,
                    diagnostic=(
                        "Broker reconciliation was not evaluated."
                    ),
                )
            )

        evidence.append(
            AlertEvaluationEvidence(
                alert_key=unavailable_key,
                state=EvaluationState.EVALUATED,
                diagnostic=(
                    "All leg expiration timings are available."
                    if complete
                    else "Unavailable leg timings were identified."
                ),
                condition_cleared=complete,
            )
        )

    return tuple(evidence)


def build_unified_monitoring_result(
    *,
    evaluated_at: datetime,
    expiration_assessment: PortfolioExpirationAssessment,
    risk_report: PortfolioRiskReport | None = None,
    financial_unavailable_reason: str | None = None,
) -> PortfolioMonitoringResult:
    """Combine independently evaluated monitoring domains.

    A missing financial report does not establish financial
    clearance. Missing positions do not establish closure.

    Financial observations require matching portfolio provenance.
    Missing or mismatched fingerprints exclude the financial
    report while preserving independent expiration monitoring.

    Expiration timing does not establish actual broker
    settlement, exercise, assignment or reconciliation.

    This function performs no database writes, broker requests,
    order execution or financial valuation.
    """
    timestamp = _utc_timestamp(evaluated_at)

    if financial_unavailable_reason is not None:
        if not isinstance(financial_unavailable_reason, str):
            raise TypeError(
                "financial_unavailable_reason must be a string"
            )

        if not financial_unavailable_reason.strip():
            raise ValueError(
                "financial_unavailable_reason must not be empty"
            )

        if risk_report is not None:
            raise ValueError(
                "A financial report and an unavailable reason "
                "cannot both be supplied."
            )

    if not isinstance(
        expiration_assessment,
        PortfolioExpirationAssessment,
    ):
        raise TypeError(
            "expiration_assessment must be a "
            "PortfolioExpirationAssessment"
        )

    if expiration_assessment.evaluated_at != timestamp:
        raise ValueError(
            "Expiration assessment timestamp mismatch."
        )

    if risk_report is not None:
        if not isinstance(risk_report, PortfolioRiskReport):
            raise TypeError(
                "risk_report must be a PortfolioRiskReport"
            )

        if risk_report.evaluated_at is None:
            raise ValueError(
                "Unified monitoring requires a timestamp-aware "
                "financial risk report."
            )

        if _utc_timestamp(risk_report.evaluated_at) != timestamp:
            raise ValueError(
                "Financial risk report timestamp mismatch."
            )

    # Matching timestamps alone do not establish that both
    # analytical domains evaluated identical holdings.
    #
    # Exclude unverified financial reports before generating
    # financial alerts or authorization evidence.

    if risk_report is not None:
        financial_fingerprint = risk_report.portfolio_fingerprint
        expiration_fingerprint = (
            expiration_assessment.portfolio_fingerprint
        )

        if (
            financial_fingerprint is None
            or expiration_fingerprint is None
        ):
            financial_unavailable_reason = (
                "Portfolio provenance unavailable. "
                "Financial observations cannot be verified "
                "against the expiration assessment."
            )
            risk_report = None

        elif financial_fingerprint != expiration_fingerprint:
            financial_unavailable_reason = (
                "Portfolio provenance mismatch. "
                "Financial and expiration assessments "
                "represent different portfolio holdings."
            )
            risk_report = None

    expiration_alerts = generate_expiration_alerts(
        expiration_assessment
    )

    alerts = list(expiration_alerts)

    evidence = list(
        _expiration_evidence(
            expiration_assessment,
            expiration_alerts,
        )
    )

    if risk_report is not None:
        financial_result = monitor_portfolio_risk(
            risk_report,
            evaluated_at=timestamp,
        )

        alerts.extend(financial_result.alerts)
        evidence.extend(_financial_evidence(risk_report))

    availability_key = (
        AlertCategory.RISK_LIMIT.value,
        "Financial evaluation unavailable",
        "",
        "",
    )

    financial_available = (
        risk_report is not None
        and bool(risk_report.checks)
        and risk_report.has_complete_check_coverage
        and all(
            (
                check.effective_observation_state
                == RiskObservationState.STRUCTURALLY_UNBOUNDED
            )
            or (
                check.effective_observation_state
                == RiskObservationState.QUANTIFIED
                and _finite_observation(check.observed)
            )
            for check in risk_report.checks
        )
    )

    if financial_available:
        evidence.append(
            AlertEvaluationEvidence(
                alert_key=availability_key,
                state=EvaluationState.EVALUATED,
                diagnostic=(
                    "Financial risk report supplied with "
                    "available risk-check observations."
                ),
                condition_cleared=True,
            )
        )
    else:
        if risk_report is None:
            diagnostic = (
                financial_unavailable_reason
                or "Financial risk report unavailable."
            )
        elif not risk_report.checks:
            diagnostic = (
                "Financial risk report contains no evaluated checks."
            )
        elif risk_report.check_manifest is None:
            diagnostic = (
                "Financial risk report has no expected-check manifest."
            )
        elif not risk_report.has_complete_check_coverage:
            coverage = risk_report.check_coverage

            diagnostic = (
                "Financial risk-check coverage is incomplete: "
                f"missing={len(coverage.missing_identities)}, "
                f"unexpected={len(coverage.unexpected_identities)}, "
                f"duplicate={len(coverage.duplicate_identities)}."
            )
        else:
            diagnostic = (
                "One or more financial risk-check observations "
                "are unavailable or nonfinite."
            )

        alerts.append(
            PortfolioAlert(
                alert_id=str(uuid4()),
                category=AlertCategory.RISK_LIMIT,
                severity=AlertSeverity.CRITICAL,
                metric=availability_key[1],
                message=diagnostic,
                observed_value=1.0,
                threshold_value=0.0,
                created_at=timestamp,
            )
        )

        evidence.append(
            AlertEvaluationEvidence(
                alert_key=availability_key,
                state=EvaluationState.EVALUATED,
                diagnostic=(
                    "Financial evaluation availability "
                    "condition evaluated."
                ),
            )
        )

    identities = [
        _alert_identity(alert)
        for alert in alerts
    ]

    if len(identities) != len(set(identities)):
        raise ValueError(
            "Duplicate unified monitoring alert identity."
        )

    severity_order = {
        AlertSeverity.CRITICAL: 0,
        AlertSeverity.WARNING: 1,
        AlertSeverity.INFO: 2,
    }

    alerts.sort(
        key=lambda alert: (
            severity_order[alert.severity],
            *_alert_identity(alert),
        )
    )

    completeness = MonitoringCompleteness(
        evaluated_at=timestamp,
        evidence=tuple(
            sorted(
                evidence,
                key=lambda item: item.alert_key,
            )
        ),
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
        completeness=completeness,
    )
