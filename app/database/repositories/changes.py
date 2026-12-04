
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    MonitoringSnapshotRecord,
    PortfolioAlertChangeRecord,
)
from app.monitoring.models import (
    AlertChange,
    AlertChangeType,
    PortfolioChangeReport,
)


def save_alert_changes(
    session: Session,
    previous_snapshot_id: int,
    current_snapshot_id: int,
    report: PortfolioChangeReport,
) -> int:
    """
    Persist alert changes between two saved monitoring snapshots.

    Both snapshot IDs must refer to existing database records.
    All changes are inserted atomically.
    Returns the number of persisted changes.
    """
    if not isinstance(report, PortfolioChangeReport):
        raise TypeError(
            "report must be a PortfolioChangeReport"
        )

    if (
        not isinstance(previous_snapshot_id, int)
        or isinstance(previous_snapshot_id, bool)
        or previous_snapshot_id < 1
    ):
        raise ValueError("previous_snapshot_id must be positive")

    if (
        not isinstance(current_snapshot_id, int)
        or isinstance(current_snapshot_id, bool)
        or current_snapshot_id < 1
    ):
        raise ValueError("current_snapshot_id must be positive")

    if previous_snapshot_id == current_snapshot_id:
        raise ValueError("Snapshot IDs must be different")

    try:
        previous = session.get(
            MonitoringSnapshotRecord,
            previous_snapshot_id,
        )
        current = session.get(
            MonitoringSnapshotRecord,
            current_snapshot_id,
        )

        if previous is None or current is None:
            raise ValueError("Both monitoring snapshots must exist")

        if previous.evaluated_at != report.previous_evaluated_at:
            raise ValueError(
                "Previous snapshot timestamp does not match report"
            )

        if current.evaluated_at != report.current_evaluated_at:
            raise ValueError(
                "Current snapshot timestamp does not match report"
            )

        for change in report.changes:
            session.add(
                PortfolioAlertChangeRecord(
                    previous_snapshot_id=previous_snapshot_id,
                    current_snapshot_id=current_snapshot_id,
                    change_type=change.change_type.value,
                    alert_key=list(change.alert_key),
                    message=change.message,
                )
            )

        session.flush()
        saved_count = len(report.changes)
        session.commit()

        return saved_count

    except Exception:
        session.rollback()
        raise


def get_alert_changes(
    session: Session,
    previous_snapshot_id: int,
    current_snapshot_id: int,
) -> tuple[AlertChange, ...]:
    """Retrieve persisted alert changes for a snapshot pair."""

    statement = (
        select(PortfolioAlertChangeRecord)
        .where(
            PortfolioAlertChangeRecord.previous_snapshot_id
            == previous_snapshot_id,
            PortfolioAlertChangeRecord.current_snapshot_id
            == current_snapshot_id,
        )
        .order_by(
            PortfolioAlertChangeRecord.change_type,
            PortfolioAlertChangeRecord.id,
        )
    )

    records = session.execute(statement).scalars().all()

    return tuple(
        AlertChange(
            change_type=AlertChangeType(record.change_type),
            alert_key=tuple(record.alert_key),
            previous_alert=None,
            current_alert=None,
            message=record.message,
        )
        for record in records
    )
