"""Recover original observations associated with open alert lifecycles."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    MonitoringSnapshotRecord,
    PortfolioAlertLifecycleRecord,
    PortfolioAlertRecord,
)
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    PortfolioAlert,
)


class HistoricalObservationError(RuntimeError):
    """An open lifecycle has missing or ambiguous observation provenance."""


@dataclass(frozen=True)
class HistoricalAlertObservation:
    """Original persisted observation associated with an open lifecycle."""

    lifecycle_id: int
    snapshot_id: int
    alert_record_id: int
    evaluated_at: datetime
    alert: PortfolioAlert

    @property
    def alert_key(self) -> tuple[str, str, str, str]:
        return (
            self.alert.category.value,
            self.alert.metric,
            self.alert.underlying_symbol or "",
            self.alert.position_id or "",
        )


def get_open_alert_observations(
    session: Session,
) -> tuple[HistoricalAlertObservation, ...]:
    """Recover exact historical observations for open alert lifecycles.

    Retrieve referenced snapshots and their alerts in bulk, then
    match exact identities without repeated per-lifecycle scans.

    Missing or ambiguous historical observations are rejected.
    Historical observations are never rewritten or refreshed.
    """
    lifecycle = PortfolioAlertLifecycleRecord
    snapshot = MonitoringSnapshotRecord
    alert = PortfolioAlertRecord

    open_rows = session.execute(
        select(lifecycle, snapshot)
        .select_from(lifecycle)
        .outerjoin(
            snapshot,
            snapshot.evaluated_at == lifecycle.last_seen_at,
        )
        .where(lifecycle.resolved_at.is_(None))
        .order_by(lifecycle.id, snapshot.id)
    ).all()

    if not open_rows:
        return ()

    requested_snapshots = (
        select(snapshot.id)
        .join(
            lifecycle,
            lifecycle.last_seen_at == snapshot.evaluated_at,
        )
        .where(lifecycle.resolved_at.is_(None))
        .distinct()
    )

    alert_rows = session.scalars(
        select(alert)
        .where(alert.snapshot_id.in_(requested_snapshots))
        .order_by(alert.id)
    ).all()

    candidates = {}

    for record in alert_rows:
        key = (
            record.snapshot_id,
            record.category,
            record.metric,
            record.underlying_symbol or "",
            record.position_id or "",
        )

        candidates.setdefault(key, []).append(record)

    observations = {}
    lifecycle_ids = set()
    identities = set()

    for lifecycle_record, snapshot_record in open_rows:
        lifecycle_id = lifecycle_record.id
        lifecycle_ids.add(lifecycle_id)

        key = (
            lifecycle_record.category,
            lifecycle_record.metric,
            lifecycle_record.underlying_symbol,
            lifecycle_record.position_id,
        )

        if snapshot_record is None:
            continue

        matches = candidates.get(
            (snapshot_record.id, *key),
            (),
        )

        if not matches:
            continue

        if len(matches) != 1 or lifecycle_id in observations:
            raise HistoricalObservationError(
                f"Ambiguous observation for lifecycle {lifecycle_id}."
            )

        record = matches[0]

        domain_alert = PortfolioAlert(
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

        observation = HistoricalAlertObservation(
            lifecycle_id=lifecycle_id,
            snapshot_id=snapshot_record.id,
            alert_record_id=record.id,
            evaluated_at=snapshot_record.evaluated_at,
            alert=domain_alert,
        )

        if observation.alert_key != key:
            raise HistoricalObservationError(
                "Observation identity mismatch."
            )

        if observation.evaluated_at != lifecycle_record.last_seen_at:
            raise HistoricalObservationError(
                "Observation timestamp mismatch."
            )

        if key in identities:
            raise HistoricalObservationError(
                "Duplicate open lifecycle identities."
            )

        identities.add(key)
        observations[lifecycle_id] = observation

    missing = sorted(lifecycle_ids - observations.keys())

    if missing:
        raise HistoricalObservationError(
            f"Missing historical observations for lifecycle IDs: {missing}."
        )

    return tuple(
        observations[key]
        for key in sorted(observations)
    )
