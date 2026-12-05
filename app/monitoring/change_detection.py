
from __future__ import annotations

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
    observed numerical values. Numerical movement is reported when
    the alert remains at the same severity.

    Duplicate alert identities within either snapshot are rejected.

    This function does not infer position openings or closures.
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
            changes.append(
                AlertChange(
                    change_type=AlertChangeType.RESOLVED,
                    alert_key=key,
                    previous_alert=old,
                    current_alert=None,
                    message=f"Alert resolved: {old.metric}.",
                )
            )
            continue

        if old is None or new is None:
            continue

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

        if new_rank < old_rank:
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
            changes.append(
                AlertChange(
                    change_type=(
                        AlertChangeType.IMPROVED
                        if (
                            old.observed_value is not None
                            and new.observed_value is not None
                            and abs(new.observed_value)
                            < abs(old.observed_value)
                        )
                        else AlertChangeType.WORSENED
                    ),
                    alert_key=key,
                    previous_alert=old,
                    current_alert=new,
                    message=(
                        f"{new.metric} changed from "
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
