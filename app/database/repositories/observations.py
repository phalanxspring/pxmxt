"""Recover original observations associated with alert lifecycles."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from itertools import batched

from sqlalchemy import and_, func, select, true
from sqlalchemy.orm import Session, aliased

from app.database.models import (
    MonitoringEvaluationEvidenceRecord,
    MonitoringSnapshotRecord,
    PortfolioAlertLifecycleRecord,
    PortfolioAlertRecord,
)
from app.monitoring.completeness import FINANCIAL_AVAILABILITY_KEY, EvaluationState
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    PortfolioAlert,
    PortfolioAlertLifecycle,
)


class HistoricalObservationError(RuntimeError):
    """A lifecycle has missing or ambiguous observation provenance."""


@dataclass(frozen=True)
class ObservationEvidence:
    """Latest cycle context is independent of the original source identity."""

    source_state: EvaluationState | None
    latest_snapshot_id: int
    latest_cycle_at: datetime
    latest_state: EvaluationState | None
    latest_condition_cleared: bool
    financial_evaluation_available: bool | None
    resolution_confirmed: bool


@dataclass(frozen=True)
class HistoricalAlertObservation:
    """Original persisted observation associated with a lifecycle."""

    lifecycle_id: int
    snapshot_id: int
    alert_record_id: int
    evaluated_at: datetime
    alert: PortfolioAlert
    # Query-time context must not change equality of retained observations.
    evidence: ObservationEvidence | None = field(default=None, compare=False)

    @property
    def alert_key(self) -> tuple[str, str, str, str]:
        return (
            self.alert.category.value,
            self.alert.metric,
            self.alert.underlying_symbol or "",
            self.alert.position_id or "",
        )


def _match_observations(requested, rows) -> dict[int, HistoricalAlertObservation]:
    """Require one source per exact instant and key, regardless of row order.

    Provenance establishes attribution only, never freshness or evaluation state.
    """
    matches = {}
    for record, evaluated_at, evidence in rows:
        key = (
            record.category,
            record.metric,
            record.underlying_symbol or "",
            record.position_id or "",
        )
        lifecycle_id = requested.get((evaluated_at, key))
        if lifecycle_id is None:
            continue
        if lifecycle_id in matches:
            raise HistoricalObservationError(
                f"Ambiguous observation for lifecycle {lifecycle_id}."
            )

        matches[lifecycle_id] = HistoricalAlertObservation(
            lifecycle_id=lifecycle_id,
            snapshot_id=record.snapshot_id,
            alert_record_id=record.id,
            evaluated_at=evaluated_at,
            evidence=evidence,
            alert=PortfolioAlert(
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
            ),
        )

    missing = sorted(set(requested.values()) - matches.keys())
    if missing:
        raise HistoricalObservationError(
            f"Missing historical observations for lifecycle IDs: {missing}."
        )
    return matches


def _source_query():
    return select(
        PortfolioAlertRecord, MonitoringSnapshotRecord.evaluated_at
    ).join(
        MonitoringSnapshotRecord,
        PortfolioAlertRecord.snapshot_id == MonitoringSnapshotRecord.id,
    )


def get_open_alert_observations(
    session: Session,
) -> tuple[HistoricalAlertObservation, ...]:
    """Keep monitoring recovery at two reads regardless of open inventory."""
    lifecycle = PortfolioAlertLifecycleRecord
    requested = {}
    identities = set()
    for row in session.scalars(
        select(lifecycle)
        .where(lifecycle.resolved_at.is_(None))
        .order_by(lifecycle.id)
    ):
        key = (row.category, row.metric, row.underlying_symbol, row.position_id)
        if key in identities:
            raise HistoricalObservationError("Duplicate open lifecycle identities.")
        identities.add(key)
        requested[row.last_seen_at, key] = row.id

    if not requested:
        return ()

    times = select(lifecycle.last_seen_at).where(lifecycle.resolved_at.is_(None))
    rows = session.execute(
        _source_query().where(MonitoringSnapshotRecord.evaluated_at.in_(times))
    )
    matches = _match_observations(
        requested, ((record, at, None) for record, at in rows)
    )
    return tuple(matches[id_] for id_ in requested.values())


def _identity_join(evidence, snapshot_id):
    episode = PortfolioAlertLifecycleRecord
    return and_(
        evidence.snapshot_id == snapshot_id,
        evidence.category == episode.category,
        evidence.metric == episode.metric,
        evidence.underlying_symbol == episode.underlying_symbol,
        evidence.position_id == episode.position_id,
    )


def _with_evidence(statement):
    """Join indexed exact evidence without materializing the latest inventory."""
    snapshot = MonitoringSnapshotRecord
    latest = (
        select(snapshot.id, snapshot.evaluated_at, snapshot.has_completeness)
        .order_by(snapshot.evaluated_at.desc(), snapshot.id.desc())
        .limit(1)
        .subquery()
    )
    source = aliased(MonitoringEvaluationEvidenceRecord)
    current = aliased(MonitoringEvaluationEvidenceRecord)
    financial = aliased(MonitoringEvaluationEvidenceRecord)
    resolution = aliased(MonitoringEvaluationEvidenceRecord)
    resolved_cycle = aliased(snapshot)
    category, metric, symbol, position = FINANCIAL_AVAILABILITY_KEY
    # A later reopening must not erase evidence at this episode's resolution.
    cleared_at_resolution = (
        select(resolution.id)
        .join(resolved_cycle, resolved_cycle.id == resolution.snapshot_id)
        .where(
            resolved_cycle.evaluated_at == PortfolioAlertLifecycleRecord.resolved_at,
            resolved_cycle.has_completeness.is_(True),
            _identity_join(resolution, resolved_cycle.id),
            resolution.state == EvaluationState.EVALUATED.value,
            resolution.condition_cleared.is_(True),
        )
        .correlate(PortfolioAlertLifecycleRecord)
        .exists()
    )
    return (
        statement.join(latest, true())
        .outerjoin(source, _identity_join(source, snapshot.id))
        .outerjoin(current, _identity_join(current, latest.c.id))
        .outerjoin(
            financial,
            and_(
                financial.snapshot_id == latest.c.id,
                financial.category == category,
                financial.metric == metric,
                financial.underlying_symbol == symbol,
                financial.position_id == position,
            ),
        )
        .add_columns(
            snapshot.has_completeness.label("source_aware"),
            source.state.label("source_state"),
            source.condition_cleared.label("source_cleared"),
            latest.c.id.label("latest_id"),
            latest.c.evaluated_at.label("latest_at"),
            latest.c.has_completeness.label("latest_aware"),
            current.state.label("latest_state"),
            current.condition_cleared.label("latest_cleared"),
            financial.state.label("financial_state"),
            financial.condition_cleared.label("availability_cleared"),
            cleared_at_resolution.label("resolution_confirmed"),
        )
    )


def _state(has_completeness: bool, value: str | None) -> EvaluationState | None:
    # A legacy cycle has no evaluation contract. Missing aware evidence is
    # explicitly NOT_EVALUATED, as in MonitoringCompleteness.state_for.
    if not has_completeness:
        return None
    return EvaluationState(value) if value else EvaluationState.NOT_EVALUATED


def _evidence_rows(rows):
    for row in rows:
        if row.source_cleared:
            raise HistoricalObservationError("Present alert has clearance evidence.")
        financial_available = None
        if _state(row.latest_aware, row.financial_state) is EvaluationState.EVALUATED:
            # The evaluated condition is *unavailability*. Only its explicit
            # clearance establishes a successful portfolio evaluation.
            financial_available = bool(row.availability_cleared)
        yield row.PortfolioAlertRecord, row.evaluated_at, ObservationEvidence(
            source_state=_state(row.source_aware, row.source_state),
            latest_snapshot_id=row.latest_id,
            latest_cycle_at=row.latest_at,
            latest_state=_state(row.latest_aware, row.latest_state),
            latest_condition_cleared=row.latest_aware and bool(row.latest_cleared),
            financial_evaluation_available=financial_available,
            resolution_confirmed=row.resolution_confirmed,
        )


def get_lifecycle_observations(
    session: Session,
    lifecycles: list[PortfolioAlertLifecycle],
) -> list[HistoricalAlertObservation]:
    """Read selected open or resolved episodes in caller order.

    Bind only lifecycle IDs. Joining scope in SQL avoids loading every other
    alert in a large snapshot. Only NULL and the empty string mean absent.
    """
    lifecycle = PortfolioAlertLifecycleRecord
    snapshot = MonitoringSnapshotRecord
    alert = PortfolioAlertRecord
    statement = _source_query().join(
        lifecycle,
        and_(
            lifecycle.last_seen_at == snapshot.evaluated_at,
            lifecycle.category == alert.category,
            lifecycle.metric == alert.metric,
            lifecycle.underlying_symbol == func.coalesce(alert.underlying_symbol, ""),
            lifecycle.position_id == func.coalesce(alert.position_id, ""),
        ),
    )
    statement = _with_evidence(statement)
    sources = {(item.last_seen_at, item.alert_key) for item in lifecycles}
    if len(sources) != len(lifecycles):
        raise HistoricalObservationError("Ambiguous lifecycle attribution.")

    observations = []
    # Leave room for the evidence predicates within the existing bind budget.
    for batch in batched(lifecycles, 380):
        requested = {(item.last_seen_at, item.alert_key): item.id for item in batch}
        rows = session.execute(
            statement.where(lifecycle.id.in_(list(requested.values())))
        )
        matches = _match_observations(requested, _evidence_rows(rows))
        observations.extend(matches[item.id] for item in batch)
    return observations
