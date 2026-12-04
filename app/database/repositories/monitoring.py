
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database.models import (
    MonitoringSnapshotRecord,
    PortfolioAlertRecord,
)
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)


def save_monitoring_snapshot(
    session: Session,
    result: PortfolioMonitoringResult,
) -> int:
    """
    Persist a complete monitoring snapshot and its alerts.

    The snapshot and all associated alerts are committed atomically.
    Returns the generated database snapshot ID.
    """
    if not isinstance(result, PortfolioMonitoringResult):
        raise TypeError(
            "result must be a PortfolioMonitoringResult"
        )

    snapshot = MonitoringSnapshotRecord(
        evaluated_at=result.evaluated_at,
        alert_count=result.alert_count,
        critical_count=result.critical_count,
        warning_count=result.warning_count,
        info_count=result.info_count,
    )

    for alert in result.alerts:
        snapshot.alerts.append(
            PortfolioAlertRecord(
                alert_id=alert.alert_id,
                category=alert.category.value,
                severity=alert.severity.value,
                metric=alert.metric,
                message=alert.message,
                observed_value=alert.observed_value,
                threshold_value=alert.threshold_value,
                underlying_symbol=alert.underlying_symbol,
                position_id=alert.position_id,
                created_at=alert.created_at,
            )
        )

    try:
        session.add(snapshot)
        session.flush()
        snapshot_id = snapshot.id
        session.commit()
        return snapshot_id
    except Exception:
        session.rollback()
        raise


def get_monitoring_snapshot(
    session: Session,
    snapshot_id: int,
) -> PortfolioMonitoringResult | None:
    """Retrieve a snapshot and reconstruct its monitoring result."""
    statement = (
        select(MonitoringSnapshotRecord)
        .options(joinedload(MonitoringSnapshotRecord.alerts))
        .where(MonitoringSnapshotRecord.id == snapshot_id)
    )

    snapshot = session.execute(statement).unique().scalar_one_or_none()

    if snapshot is None:
        return None

    alerts = tuple(
        PortfolioAlert(
            alert_id=record.alert_id,
            category=AlertCategory(record.category),
            severity=AlertSeverity(record.severity),
            metric=record.metric,
            message=record.message,
            observed_value=record.observed_value,
            threshold_value=record.threshold_value,
            underlying_symbol=record.underlying_symbol,
            position_id=record.position_id,
            created_at=record.created_at,
        )
        for record in snapshot.alerts
    )

    return PortfolioMonitoringResult(
        evaluated_at=snapshot.evaluated_at,
        alert_count=snapshot.alert_count,
        critical_count=snapshot.critical_count,
        warning_count=snapshot.warning_count,
        info_count=snapshot.info_count,
        alerts=alerts,
    )


def get_latest_monitoring_snapshots(
    session: Session,
    limit: int = 10,
) -> list[PortfolioMonitoringResult]:
    """Return the most recent monitoring snapshots, newest first."""
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("limit must be a positive integer")

    statement = (
        select(MonitoringSnapshotRecord)
        .options(joinedload(MonitoringSnapshotRecord.alerts))
        .order_by(
            MonitoringSnapshotRecord.evaluated_at.desc(),
            MonitoringSnapshotRecord.id.desc(),
        )
        .limit(limit)
    )

    snapshots = session.execute(statement).unique().scalars().all()

    return [
        PortfolioMonitoringResult(
            evaluated_at=snapshot.evaluated_at,
            alert_count=snapshot.alert_count,
            critical_count=snapshot.critical_count,
            warning_count=snapshot.warning_count,
            info_count=snapshot.info_count,
            alerts=tuple(
                PortfolioAlert(
                    alert_id=record.alert_id,
                    category=AlertCategory(record.category),
                    severity=AlertSeverity(record.severity),
                    metric=record.metric,
                    message=record.message,
                    observed_value=record.observed_value,
                    threshold_value=record.threshold_value,
                    underlying_symbol=record.underlying_symbol,
                    position_id=record.position_id,
                    created_at=record.created_at,
                )
                for record in snapshot.alerts
            ),
        )
        for snapshot in snapshots
    ]
