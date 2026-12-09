
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import exists, select, text
from sqlalchemy.orm import Session

from app.database.models import MonitoringSnapshotRecord
from app.database.repositories import (
    get_latest_monitoring_snapshot,
    save_alert_changes,
    save_monitoring_snapshot,
)
from app.database.repositories.lifecycle import sync_alert_lifecycle
from app.database.repositories.observations import (
    HistoricalObservationError,
    get_open_alert_observations,
)
from app.monitoring.change_detection import (
    compare_monitoring_snapshots,
)
from app.monitoring.completeness import (
    AlertEvaluationEvidence,
    EvaluationState,
    MonitoringCompleteness,
)
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    PortfolioChangeReport,
    PortfolioMonitoringResult,
)


# Fixed application-specific PostgreSQL advisory-lock keys.
_POSTGRES_LOCK_KEY_1 = 1414677319
_POSTGRES_LOCK_KEY_2 = 1


@dataclass(frozen=True)
class MonitoringCycleResult:
    """Summary of a successfully persisted monitoring cycle."""

    snapshot_id: int
    change_report: PortfolioChangeReport | None
    saved_change_count: int


def _alert_identity(alert) -> tuple[str, str, str, str]:
    return (
        alert.category.value,
        alert.metric,
        alert.underlying_symbol or "",
        alert.position_id or "",
    )


def _comparison_result(
    *,
    evaluated_at,
    alerts,
    completeness,
) -> PortfolioMonitoringResult:
    """Build a transient comparison input, never a stored snapshot."""

    return PortfolioMonitoringResult(
        evaluated_at=evaluated_at,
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
        alerts=alerts,
        completeness=completeness,
    )


def _compare_with_open_observations(
    session: Session,
    previous_result: PortfolioMonitoringResult,
    result: PortfolioMonitoringResult,
) -> tuple[
    PortfolioChangeReport,
    dict[tuple[str, str, str, str], int],
]:
    """Compare current observations with open lifecycle baselines.

    Historical observations retain their original alert timestamps
    and source snapshot IDs. Only the transient comparison envelope
    uses the immediately preceding monitoring cycle timestamp.
    """

    if result.evaluated_at <= previous_result.evaluated_at:
        raise ValueError(
            "current snapshot must be later than previous snapshot"
        )

    observations = get_open_alert_observations(session)

    previous_alerts = tuple(
        observation.alert
        for observation in observations
    )

    sources = {
        observation.alert_key: observation.snapshot_id
        for observation in observations
    }

    for observation in observations:
        if observation.evaluated_at > previous_result.evaluated_at:
            raise HistoricalObservationError(
                "Historical observation is later than "
                "the previous monitoring cycle."
            )

    current_keys = {
        _alert_identity(alert)
        for alert in result.alerts
    }

    if len(current_keys) != len(result.alerts):
        raise ValueError(
            "current snapshot contains duplicate alert identity"
        )

    completeness_aware = (
        result.completeness is not None
        or previous_result.completeness is not None
    )

    if not completeness_aware and observations:
        completeness_aware = bool(
            session.scalar(
                select(
                    exists().where(
                        MonitoringSnapshotRecord
                        .has_completeness.is_(True)
                    )
                )
            )
        )

    comparison_current = result

    # A historical completeness-aware cycle permanently prevents
    # later legacy cycles from restoring implicit clearance.
    previous_completeness = (
        MonitoringCompleteness(
            evaluated_at=previous_result.evaluated_at,
        )
        if completeness_aware
        else None
    )

    # Expiration alerts always require explicit evidence, even
    # in otherwise legacy histories. Preserve legacy behavior
    # for non-expiration identities using comparison-only evidence.
    expiration_keys = {
        key
        for key in sources.keys() | current_keys
        if key[0] == AlertCategory.EXPIRATION.value
    }

    if not completeness_aware and expiration_keys:
        evidence = tuple(
            AlertEvaluationEvidence(
                alert_key=key,
                state=EvaluationState.EVALUATED,
                diagnostic=(
                    "Legacy monitoring comparison semantics."
                ),
                condition_cleared=key not in current_keys,
            )
            for key in sorted(sources.keys() | current_keys)
            if key not in expiration_keys
        )

        comparison_current = _comparison_result(
            evaluated_at=result.evaluated_at,
            alerts=result.alerts,
            completeness=MonitoringCompleteness(
                evaluated_at=result.evaluated_at,
                evidence=evidence,
            ),
        )

    comparison_previous = _comparison_result(
        evaluated_at=previous_result.evaluated_at,
        alerts=previous_alerts,
        completeness=previous_completeness,
    )

    report = compare_monitoring_snapshots(
        comparison_previous,
        comparison_current,
    )

    provenance = {
        change.alert_key: sources[change.alert_key]
        for change in report.changes
        if change.previous_alert is not None
    }

    return report, provenance


def _persist_monitoring_cycle(
    session: Session,
    result: PortfolioMonitoringResult,
) -> MonitoringCycleResult:
    """Perform the monitoring read-compare-save sequence."""

    previous = get_latest_monitoring_snapshot(session)

    change_report = None
    previous_snapshot_id = None
    previous_observation_snapshot_ids = {}

    if previous is not None:
        previous_snapshot_id, previous_result = previous

        (
            change_report,
            previous_observation_snapshot_ids,
        ) = _compare_with_open_observations(
            session,
            previous_result,
            result,
        )

    current_snapshot_id = save_monitoring_snapshot(
        session,
        result,
    )

    saved_change_count = 0

    if (
        previous_snapshot_id is not None
        and change_report is not None
    ):
        saved_change_count = save_alert_changes(
            session,
            previous_snapshot_id=previous_snapshot_id,
            current_snapshot_id=current_snapshot_id,
            report=change_report,
            previous_observation_snapshot_ids=(
                previous_observation_snapshot_ids
            ),
        )

    # Lifecycle persistence belongs to the same transaction as
    # the monitoring snapshot and alert-change persistence.
    sync_alert_lifecycle(
        session,
        result,
    )

    return MonitoringCycleResult(
        snapshot_id=current_snapshot_id,
        change_report=change_report,
        saved_change_count=saved_change_count,
    )


def save_monitoring_cycle(
    session: Session,
    result: PortfolioMonitoringResult,
) -> MonitoringCycleResult:
    """
    Persist a monitoring result, alert changes, and alert lifecycles
    atomically.

    SQLite uses BEGIN IMMEDIATE to acquire the write reservation
    before reading the previous snapshot.

    PostgreSQL uses a transaction-level advisory lock to serialize
    monitoring cycles across concurrent processes.

    Other database dialects use a normal transaction but do not
    receive the additional cross-process serialization guarantee.

    The supplied session must not already have an active transaction.
    """

    if not isinstance(result, PortfolioMonitoringResult):
        raise TypeError(
            "result must be a PortfolioMonitoringResult"
        )

    if session.in_transaction():
        raise RuntimeError(
            "save_monitoring_cycle requires a session "
            "without an active transaction"
        )

    dialect = session.get_bind().dialect.name

    if dialect == "sqlite":
        try:
            # Acquire the SQLite write reservation before any reads.
            session.execute(text("BEGIN IMMEDIATE"))

            cycle = _persist_monitoring_cycle(
                session,
                result,
            )

            session.commit()
            return cycle

        except Exception:
            session.rollback()
            raise

    if dialect == "postgresql":
        with session.begin():
            session.execute(
                text(
                    "SELECT pg_advisory_xact_lock(:key1, :key2)"
                ),
                {
                    "key1": _POSTGRES_LOCK_KEY_1,
                    "key2": _POSTGRES_LOCK_KEY_2,
                },
            )

            return _persist_monitoring_cycle(
                session,
                result,
            )

    # Fallback for other database dialects.
    with session.begin():
        return _persist_monitoring_cycle(
            session,
            result,
        )
