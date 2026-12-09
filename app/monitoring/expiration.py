from __future__ import annotations

from uuid import uuid4

from app.analytics.portfolio_expiration import (
    ExpirationStatus,
    PortfolioExpirationAssessment,
)
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    PortfolioAlert,
)


def generate_expiration_alerts(
    assessment: PortfolioExpirationAssessment,
) -> tuple[PortfolioAlert, ...]:
    """Generate position-scoped expiration alerts.

    This function returns alerts, not a complete monitoring
    snapshot. Missing financial risk alerts must not be
    interpreted as resolved.

    Modeled expiration does not establish broker settlement,
    exercise, assignment, or position closure.
    """

    if not isinstance(
        assessment,
        PortfolioExpirationAssessment,
    ):
        raise TypeError(
            "assessment must be a "
            "PortfolioExpirationAssessment"
        )

    alerts: list[PortfolioAlert] = []

    def add_alert(
        *,
        position,
        metric: str,
        severity: AlertSeverity,
        message: str,
        observed_value: float | None,
        threshold_value: float | None = None,
    ) -> None:
        scope = (
            f"[underlying={position.underlying_symbol}, "
            f"position={position.position_id}]"
        )

        alerts.append(
            PortfolioAlert(
                alert_id=str(uuid4()),
                category=AlertCategory.EXPIRATION,
                severity=severity,
                metric=metric,
                message=f"{scope} {message}",
                observed_value=observed_value,
                threshold_value=threshold_value,
                underlying_symbol=position.underlying_symbol,
                position_id=position.position_id,
                created_at=assessment.evaluated_at,
            )
        )

    for position in assessment.positions:
        proximity_legs = tuple(
            leg
            for leg in position.legs
            if leg.status in (
                ExpirationStatus.APPROACHING_EXPIRATION,
                ExpirationStatus.IMMINENT_EXPIRATION,
            )
        )

        if proximity_legs:
            imminent = any(
                leg.status
                == ExpirationStatus.IMMINENT_EXPIRATION
                for leg in proximity_legs
            )

            remaining = min(
                leg.remaining_seconds
                for leg in proximity_legs
            )

            add_alert(
                position=position,
                metric="Expiration proximity",
                severity=(
                    AlertSeverity.CRITICAL
                    if imminent
                    else AlertSeverity.WARNING
                ),
                message=(
                    f"Modeled expiration cutoff in "
                    f"{remaining:.6f} seconds."
                ),
                observed_value=remaining,
            )

        if position.reconciliation_leg_count:
            count = position.reconciliation_leg_count

            add_alert(
                position=position,
                metric="Expiration reconciliation required",
                severity=AlertSeverity.CRITICAL,
                message=(
                    f"{count} leg(s) reached the modeled "
                    "expiration cutoff. Broker reconciliation "
                    "is required. Settlement, exercise, "
                    "assignment and closure remain unconfirmed."
                ),
                observed_value=float(count),
                threshold_value=0.0,
            )

        if position.unavailable_leg_count:
            count = position.unavailable_leg_count

            add_alert(
                position=position,
                metric="Expiration timing unavailable",
                severity=AlertSeverity.CRITICAL,
                message=(
                    f"Expiration timing is unavailable for "
                    f"{count} leg(s). Expiration status "
                    "cannot be safely established."
                ),
                observed_value=float(count),
                threshold_value=0.0,
            )

    severity_order = {
        AlertSeverity.CRITICAL: 0,
        AlertSeverity.WARNING: 1,
        AlertSeverity.INFO: 2,
    }

    alerts.sort(
        key=lambda alert: (
            severity_order[alert.severity],
            alert.category.value,
            alert.metric,
            alert.underlying_symbol or "",
            alert.position_id or "",
        )
    )

    return tuple(alerts)
