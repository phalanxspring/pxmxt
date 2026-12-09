
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.database.models import (
    MonitoringEvaluationEvidenceRecord,
    MonitoringSnapshotRecord,
    PortfolioAlertRecord,
)
from app.monitoring.completeness import (
    AlertEvaluationEvidence,
    EvaluationState,
    MonitoringCompleteness,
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
    Add a monitoring snapshot and its alerts to the current transaction.

    The caller owns transaction commit and rollback.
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
        has_completeness=result.completeness is not None,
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

    if result.completeness is not None:
        for evidence in result.completeness.evidence:
            category, metric, symbol, position_id = (
                evidence.alert_key
            )

            snapshot.evaluation_evidence.append(
                MonitoringEvaluationEvidenceRecord(
                    category=category,
                    metric=metric,
                    underlying_symbol=symbol,
                    position_id=position_id,
                    state=evidence.state.value,
                    diagnostic=evidence.diagnostic,
                    condition_cleared=evidence.condition_cleared,
                )
            )

    session.add(snapshot)
    session.flush()

    return snapshot.id


def _to_monitoring_completeness(
    snapshot: MonitoringSnapshotRecord,
) -> MonitoringCompleteness | None:
    """Reconstruct persisted identity-specific evaluation evidence."""

    records = snapshot.evaluation_evidence

    if not snapshot.has_completeness:
        if records:
            raise ValueError(
                "Legacy snapshot contains completeness evidence."
            )

        return None

    return MonitoringCompleteness(
        evaluated_at=snapshot.evaluated_at,
        evidence=tuple(
            AlertEvaluationEvidence(
                alert_key=(
                    record.category,
                    record.metric,
                    record.underlying_symbol,
                    record.position_id,
                ),
                state=EvaluationState(record.state),
                diagnostic=record.diagnostic,
                condition_cleared=record.condition_cleared,
            )
            for record in records
        ),
    )


def _to_monitoring_result(
    snapshot: MonitoringSnapshotRecord,
) -> PortfolioMonitoringResult:
    """Convert a database snapshot into its domain model."""
    alerts = tuple(
        PortfolioAlert(
            alert_id=alert.alert_id,
            category=AlertCategory(alert.category),
            severity=AlertSeverity(alert.severity),
            metric=alert.metric,
            message=alert.message,
            observed_value=alert.observed_value,
            threshold_value=alert.threshold_value,
            underlying_symbol=alert.underlying_symbol,
            position_id=alert.position_id,
            created_at=alert.created_at,
        )
        for alert in snapshot.alerts
    )

    return PortfolioMonitoringResult(
        evaluated_at=snapshot.evaluated_at,
        alert_count=snapshot.alert_count,
        critical_count=snapshot.critical_count,
        warning_count=snapshot.warning_count,
        info_count=snapshot.info_count,
        alerts=alerts,
        completeness=_to_monitoring_completeness(snapshot),
    )


def get_monitoring_snapshot(
    session: Session,
    snapshot_id: int,
) -> PortfolioMonitoringResult | None:
    """Retrieve one monitoring snapshot by its database ID."""
    statement = (
        select(MonitoringSnapshotRecord)
        .options(
            joinedload(MonitoringSnapshotRecord.alerts),
            selectinload(
                MonitoringSnapshotRecord.evaluation_evidence
            ),
        )
        .where(MonitoringSnapshotRecord.id == snapshot_id)
    )

    snapshot = (
        session.execute(statement)
        .unique()
        .scalar_one_or_none()
    )

    if snapshot is None:
        return None

    return _to_monitoring_result(snapshot)


def get_latest_monitoring_snapshot(
    session: Session,
) -> tuple[int, PortfolioMonitoringResult] | None:
    """
    Retrieve the newest monitoring snapshot and its database ID.

    Returns None when no snapshots have been persisted.
    """
    statement = (
        select(MonitoringSnapshotRecord)
        .options(
            joinedload(MonitoringSnapshotRecord.alerts),
            selectinload(
                MonitoringSnapshotRecord.evaluation_evidence
            ),
        )
        .order_by(
            MonitoringSnapshotRecord.evaluated_at.desc(),
            MonitoringSnapshotRecord.id.desc(),
        )
        .limit(1)
    )

    snapshot = (
        session.execute(statement)
        .unique()
        .scalar_one_or_none()
    )

    if snapshot is None:
        return None

    return snapshot.id, _to_monitoring_result(snapshot)


def get_latest_monitoring_snapshots(
    session: Session,
    limit: int = 10,
) -> list[PortfolioMonitoringResult]:
    """Retrieve the latest monitoring snapshots."""
    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or limit <= 0
    ):
        raise ValueError("limit must be a positive integer")

    statement = (
        select(MonitoringSnapshotRecord)
        .options(
            joinedload(MonitoringSnapshotRecord.alerts),
            selectinload(
                MonitoringSnapshotRecord.evaluation_evidence
            ),
        )
        .order_by(
            MonitoringSnapshotRecord.evaluated_at.desc(),
            MonitoringSnapshotRecord.id.desc(),
        )
        .limit(limit)
    )

    snapshots = (
        session.execute(statement)
        .unique()
        .scalars()
        .all()
    )

    return [
        _to_monitoring_result(snapshot)
        for snapshot in snapshots
    ]
