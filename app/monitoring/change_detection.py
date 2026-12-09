
from __future__ import annotations

from enum import Enum

from app.monitoring.models import (
    AlertChange,
    AlertChangeType,
    AlertSeverity,
    PortfolioChangeReport,
    PortfolioMonitoringResult,
)


_SEVERITY_RANK = {
    AlertSeverity.INFO: 0,
    AlertSeverity.WARNING: 1,
    AlertSeverity.CRITICAL: 2,
}


class MetricDirection(Enum):
    """Describe how numerical movement affects risk."""

    LOWER_IS_BETTER = "lower_is_better"
    HIGHER_IS_BETTER = "higher_is_better"
    UNKNOWN = "unknown"


_METRIC_DIRECTIONS = {
    "Total maximum loss": MetricDirection.LOWER_IS_BETTER,
    "Total capital at risk": MetricDirection.LOWER_IS_BETTER,
    "Buying power requirement": MetricDirection.LOWER_IS_BETTER,
    "Absolute delta": MetricDirection.LOWER_IS_BETTER,
    "Absolute gamma": MetricDirection.LOWER_IS_BETTER,
    "Absolute theta": MetricDirection.LOWER_IS_BETTER,
    "Absolute vega": MetricDirection.LOWER_IS_BETTER,
    "Absolute rho": MetricDirection.LOWER_IS_BETTER,
    "Gross delta": MetricDirection.LOWER_IS_BETTER,
    "Gross gamma": MetricDirection.LOWER_IS_BETTER,
    "Gross theta": MetricDirection.LOWER_IS_BETTER,
    "Gross vega": MetricDirection.LOWER_IS_BETTER,
    "Gross rho": MetricDirection.LOWER_IS_BETTER,
    "Stress loss": MetricDirection.LOWER_IS_BETTER,
    "Expiration proximity": MetricDirection.HIGHER_IS_BETTER,
    "Expiration reconciliation required": MetricDirection.LOWER_IS_BETTER,
    "Expiration timing unavailable": MetricDirection.LOWER_IS_BETTER,
}


def _metric_direction(metric: str) -> MetricDirection:
    """Return the explicitly configured direction for a metric."""

    if metric in _METRIC_DIRECTIONS:
        return _METRIC_DIRECTIONS[metric]

    # Stress metrics include a dynamically generated scenario name.
    if metric.startswith("Stress loss: "):
        return MetricDirection.LOWER_IS_BETTER

    # Concentration metrics include dynamic underlying symbols
    # and position identifiers.
    if metric.endswith("defined-risk concentration"):
        return MetricDirection.LOWER_IS_BETTER

    return MetricDirection.UNKNOWN

def _classify_numerical_change(
    metric: str,
    previous: float | None,
    current: float | None,
) -> AlertChangeType:
    """Classify numerical movement using metric semantics."""

    direction = _metric_direction(metric)

    if previous is None or current is None:
        return AlertChangeType.WORSENED

    if direction == MetricDirection.LOWER_IS_BETTER:
        return (
            AlertChangeType.IMPROVED
            if current < previous
            else AlertChangeType.WORSENED
        )

    if direction == MetricDirection.HIGHER_IS_BETTER:
        return (
            AlertChangeType.IMPROVED
            if current > previous
            else AlertChangeType.WORSENED
        )

    return AlertChangeType.WORSENED


def _alert_key(alert) -> tuple[str, str, str, str]:
    """Return a stable identity for an alert across snapshots."""
    return (
        alert.category.value,
        alert.metric,
        alert.underlying_symbol or "",
        alert.position_id or "",
    )


def _index_alerts(
    alerts,
    snapshot_name: str,
) -> dict[tuple[str, str, str, str], object]:
    """Index alerts while rejecting duplicate stable identities."""
    indexed = {}

    for alert in alerts:
        key = _alert_key(alert)

        if key in indexed:
            raise ValueError(
                f"{snapshot_name} snapshot contains duplicate "
                f"alert identity: {key!r}"
            )

        indexed[key] = alert

    return indexed


def _format_value(value: float | None) -> str:
    if value is None:
        return "unavailable"

    return f"{value:.4f}"


def compare_monitoring_snapshots(
    previous: PortfolioMonitoringResult,
    current: PortfolioMonitoringResult,
) -> PortfolioChangeReport:
    """
    Compare two portfolio monitoring snapshots.

    Detects new, worsened, improved, and resolved alerts.

    Severity changes are evaluated independently from changes in
    observed numerical values. Numerical movement is classified
    using explicitly configured metric directions.

    Unknown metrics are conservatively classified as worsened
    when their observed values change.

    Duplicate alert identities within either snapshot are rejected.

    Legacy-to-legacy comparisons retain implicit resolution.

    When either snapshot supplies completeness metadata, resolution
    requires explicit clearance for the exact alert identity in the
    current snapshot. Improvements require successful current
    evaluation of that identity.

    Missing or incomplete evidence must not imply reduced risk.

    This function does not infer position openings or closures,
    and does not maintain persistent alert state across cycles.
    """
    if not isinstance(previous, PortfolioMonitoringResult):
        raise TypeError(
            "previous must be a PortfolioMonitoringResult"
        )

    if not isinstance(current, PortfolioMonitoringResult):
        raise TypeError(
            "current must be a PortfolioMonitoringResult"
        )

    if current.evaluated_at <= previous.evaluated_at:
        raise ValueError(
            "current snapshot must be later than previous snapshot"
        )

    previous_alerts = _index_alerts(
        previous.alerts,
        "previous",
    )

    current_alerts = _index_alerts(
        current.alerts,
        "current",
    )

    changes: list[AlertChange] = []

    completeness_aware = (
        previous.completeness is not None
        or current.completeness is not None
    )

    current_completeness = current.completeness

    all_keys = sorted(
        set(previous_alerts) | set(current_alerts)
    )

    for key in all_keys:
        old = previous_alerts.get(key)
        new = current_alerts.get(key)

        if old is None and new is not None:
            changes.append(
                AlertChange(
                    change_type=AlertChangeType.NEW,
                    alert_key=key,
                    previous_alert=None,
                    current_alert=new,
                    message=f"New alert: {new.metric}. {new.message}",
                )
            )
            continue

        if old is not None and new is None:
            message = f"Alert resolved: {old.metric}."

            if completeness_aware:
                if (
                    current_completeness is None
                    or not current_completeness.can_resolve(key)
                ):
                    continue

                evidence = current_completeness.evidence_for(key)

                message = (
                    f"{message} Clearance evidence: "
                    f"{evidence.diagnostic}"
                )

            changes.append(
                AlertChange(
                    change_type=AlertChangeType.RESOLVED,
                    alert_key=key,
                    previous_alert=old,
                    current_alert=None,
                    message=message,
                )
            )
            continue

        if old is None or new is None:
            continue

        improvement_authorized = (
            not completeness_aware
            or (
                current_completeness is not None
                and current_completeness.was_evaluated(key)
            )
        )

        old_rank = _SEVERITY_RANK[old.severity]
        new_rank = _SEVERITY_RANK[new.severity]

        if new_rank > old_rank:
            changes.append(
                AlertChange(
                    change_type=AlertChangeType.WORSENED,
                    alert_key=key,
                    previous_alert=old,
                    current_alert=new,
                    message=(
                        f"{new.metric} worsened from "
                        f"{old.severity.value} to {new.severity.value}."
                    ),
                )
            )
            continue

        if new_rank < old_rank and improvement_authorized:
            changes.append(
                AlertChange(
                    change_type=AlertChangeType.IMPROVED,
                    alert_key=key,
                    previous_alert=old,
                    current_alert=new,
                    message=(
                        f"{new.metric} improved from "
                        f"{old.severity.value} to {new.severity.value}."
                    ),
                )
            )
            continue

        if old.observed_value != new.observed_value:
            change_type = _classify_numerical_change(
                new.metric,
                old.observed_value,
                new.observed_value,
            )

            # An unauthorized severity decrease falls through
            # to numerical comparison. Preserve deterioration,
            # but never infer improvement from incomplete evidence.
            if (
                change_type == AlertChangeType.IMPROVED
                and not improvement_authorized
            ):
                continue

            direction = _metric_direction(new.metric)

            if direction == MetricDirection.UNKNOWN:
                movement_description = (
                    "changed; direction is not configured"
                )
            elif change_type == AlertChangeType.IMPROVED:
                movement_description = "improved"
            else:
                movement_description = "worsened"

            changes.append(
                AlertChange(
                    change_type=change_type,
                    alert_key=key,
                    previous_alert=old,
                    current_alert=new,
                    message=(
                        f"{new.metric} {movement_description} from "
                        f"{_format_value(old.observed_value)} to "
                        f"{_format_value(new.observed_value)}."
                    ),
                )
            )

    changes.sort(
        key=lambda change: (
            change.change_type.value,
            change.alert_key,
        )
    )

    counts = {
        change_type: sum(
            change.change_type == change_type
            for change in changes
        )
        for change_type in AlertChangeType
    }

    return PortfolioChangeReport(
        previous_evaluated_at=previous.evaluated_at,
        current_evaluated_at=current.evaluated_at,
        change_count=len(changes),
        new_count=counts[AlertChangeType.NEW],
        worsened_count=counts[AlertChangeType.WORSENED],
        improved_count=counts[AlertChangeType.IMPROVED],
        resolved_count=counts[AlertChangeType.RESOLVED],
        changes=tuple(changes),
    )
