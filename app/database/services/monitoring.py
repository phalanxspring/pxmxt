
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.database.repositories import (
    get_latest_monitoring_snapshot,
    save_alert_changes,
    save_monitoring_snapshot,
)
from app.monitoring.change_detection import compare_monitoring_snapshots
from app.monitoring.models import (
    PortfolioChangeReport,
    PortfolioMonitoringResult,
)


@dataclass(frozen=True)
class MonitoringCycleResult:
    """Summary of a successfully persisted monitoring cycle."""

    snapshot_id: int
    change_report: PortfolioChangeReport | None
    saved_change_count: int


def save_monitoring_cycle(
    session: Session,
    result: PortfolioMonitoringResult,
) -> MonitoringCycleResult:
    """
    Persist a monitoring result and its alert changes atomically.

    The service owns the transaction boundary. The supplied session
    must not already have an active transaction.

    The first monitoring cycle stores a snapshot without a change report.
    Subsequent cycles compare against the latest persisted snapshot and
    store the resulting alert changes in the same transaction.
    """

    if not isinstance(result, PortfolioMonitoringResult):
        raise TypeError(
            "result must be a PortfolioMonitoringResult"
        )

    with session.begin():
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

    return MonitoringCycleResult(
        snapshot_id=current_snapshot_id,
        change_report=change_report,
        saved_change_count=saved_change_count,
    )
