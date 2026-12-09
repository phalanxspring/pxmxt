
from __future__ import annotations

from collections.abc import Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    MonitoringSnapshotRecord,
    PortfolioAlertChangeRecord,
    PortfolioAlertRecord,
)
from app.monitoring.models import (
    AlertChange,
    AlertChangeType,
    AlertCategory,
    AlertSeverity,
    PortfolioAlert,
    PortfolioChangeReport,
)


AlertIdentity = tuple[str, str, str, str]


def _alert_identity(alert: PortfolioAlert) -> AlertIdentity:
    return (
        alert.category.value,
        alert.metric,
        alert.underlying_symbol or "",
        alert.position_id or "",
    )


def _validate_previous_observation_sources(
    session: Session,
    *,
    previous: MonitoringSnapshotRecord,
    report: PortfolioChangeReport,
    sources: Mapping[AlertIdentity, int] | None,
) -> dict[AlertIdentity, int]:
    """Validate explicit historical observation provenance before writes."""

    if sources is None:
        return {}

    if not isinstance(sources, Mapping):
        raise TypeError(
            "previous_observation_snapshot_ids must be a mapping"
        )

    sources = dict(sources)

    if not sources:
        return {}

    changes_by_key = {}

    for change in report.changes:
        if change.alert_key in changes_by_key:
            raise ValueError("Duplicate change identity")

        changes_by_key[change.alert_key] = change

    for key, snapshot_id in sources.items():
        if (
            not isinstance(key, tuple)
            or len(key) != 4
            or not all(isinstance(item, str) for item in key)
        ):
            raise ValueError("Invalid provenance alert identity")

        if key not in changes_by_key:
            raise ValueError(
                "Provenance identity does not match a report change"
            )

        if (
            not isinstance(snapshot_id, int)
            or isinstance(snapshot_id, bool)
            or snapshot_id < 1
        ):
            raise ValueError(
                "Observation snapshot ID must be positive"
            )

        change = changes_by_key[key]

        if (
            change.change_type == AlertChangeType.NEW
            or change.previous_alert is None
        ):
            raise ValueError(
                "Historical provenance requires a previous alert"
            )

        if _alert_identity(change.previous_alert) != key:
            raise ValueError(
                "Previous alert identity does not match change"
            )

    # Load historical observations in bounded batches rather than
    # performing one database query per alert change.
    snapshot_ids = sorted(set(sources.values()))

    observations = {}

    snapshot = MonitoringSnapshotRecord
    alert = PortfolioAlertRecord

    requested = {
        (snapshot_id, key)
        for key, snapshot_id in sources.items()
    }

    batch_size = 400

    for offset in range(0, len(snapshot_ids), batch_size):
        batch = snapshot_ids[offset:offset + batch_size]

        statement = (
            select(snapshot, alert)
            .join(alert, alert.snapshot_id == snapshot.id)
            .where(snapshot.id.in_(batch))
        )

        for snapshot_record, alert_record in session.execute(statement):
            key = (
                alert_record.category,
                alert_record.metric,
                alert_record.underlying_symbol or "",
                alert_record.position_id or "",
            )

            identity = (snapshot_record.id, key)

            if identity not in requested:
                continue

            if identity in observations:
                raise ValueError(
                    "Ambiguous historical alert observation"
                )

            observations[identity] = (
                snapshot_record,
                alert_record,
            )

    for key, snapshot_id in sources.items():
        identity = (snapshot_id, key)

        if identity not in observations:
            raise ValueError(
                "Historical alert observation does not exist"
            )

        snapshot_record, alert_record = observations[identity]

        if snapshot_record.evaluated_at > previous.evaluated_at:
            raise ValueError(
                "Historical observation is later than "
                "the previous monitoring cycle"
            )

        persisted_alert = PortfolioAlert(
            alert_id=alert_record.alert_id,
            category=AlertCategory(alert_record.category),
            severity=AlertSeverity(alert_record.severity),
            metric=alert_record.metric,
            message=alert_record.message,
            observed_value=alert_record.observed_value,
            threshold_value=alert_record.threshold_value,
            underlying_symbol=alert_record.underlying_symbol,
            position_id=alert_record.position_id,
            created_at=alert_record.created_at,
        )

        expected_alert = changes_by_key[key].previous_alert

        if persisted_alert != expected_alert:
            raise ValueError(
                "Historical observation does not match previous alert"
            )

    return sources


def save_alert_changes(
    session: Session,
    previous_snapshot_id: int,
    current_snapshot_id: int,
    report: PortfolioChangeReport,
    *,
    previous_observation_snapshot_ids: (
        Mapping[AlertIdentity, int] | None
    ) = None,
) -> int:
    """
    Add alert changes between two saved monitoring snapshots
    to the current transaction.

    Both snapshot IDs must refer to existing database records.
    The caller owns transaction commit and rollback.

    Optional previous observation snapshot IDs identify the actual
    persisted observations used to evaluate individual alert changes.
    Omitted provenance remains NULL for backward compatibility.

    Returns the number of changes added to the session.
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

    observation_sources = _validate_previous_observation_sources(
        session,
        previous=previous,
        report=report,
        sources=previous_observation_snapshot_ids,
    )

    for change in report.changes:
        session.add(
            PortfolioAlertChangeRecord(
                previous_snapshot_id=previous_snapshot_id,
                current_snapshot_id=current_snapshot_id,
                previous_observation_snapshot_id=(
                    observation_sources.get(change.alert_key)
                ),
                change_type=change.change_type.value,
                alert_key=list(change.alert_key),
                message=change.message,
            )
        )

    session.flush()

    return len(report.changes)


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
