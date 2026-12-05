
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database.repositories import (
    get_latest_monitoring_snapshot,
    save_alert_changes,
    save_monitoring_snapshot,
)
from app.database.repositories.lifecycle import sync_alert_lifecycle
from app.monitoring.change_detection import compare_monitoring_snapshots
from app.monitoring.models import (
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


def _persist_monitoring_cycle(
    session: Session,
    result: PortfolioMonitoringResult,
) -> MonitoringCycleResult:
    """Perform the monitoring read-compare-save sequence."""

    previous = get_latest_monitoring_snapshot(session)

    change_report = None
    previous_snapshot_id = None

    if previous is not None:
        previous_snapshot_id, previous_result = previous

        change_report = compare_monitoring_snapshots(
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
