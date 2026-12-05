
from sqlalchemy import event
from datetime import datetime, timedelta, timezone

import pytest

from app.database.repositories import (
    get_alert_changes,
    get_latest_monitoring_snapshot,
)
from app.database.services import save_monitoring_cycle
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)


def make_monitoring_result(
    evaluated_at: datetime,
    alerts: tuple[PortfolioAlert, ...] = (),
) -> PortfolioMonitoringResult:
    """Build a monitoring result for service tests."""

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
    )


def make_warning_alert() -> PortfolioAlert:
    return PortfolioAlert(
        alert_id="test-alert-1",
        category=AlertCategory.RISK_LIMIT,
        severity=AlertSeverity.WARNING,
        metric="max_delta",
        message="Portfolio delta is approaching its configured limit",
    )


def test_first_monitoring_cycle_saves_snapshot_without_changes(
    db_session,
):
    evaluated_at = datetime.now(timezone.utc)
    result = make_monitoring_result(evaluated_at)

    cycle = save_monitoring_cycle(db_session, result)

    assert cycle.snapshot_id > 0
    assert cycle.change_report is None
    assert cycle.saved_change_count == 0

    latest = get_latest_monitoring_snapshot(db_session)

    assert latest is not None
    snapshot_id, saved_result = latest

    assert snapshot_id == cycle.snapshot_id
    assert saved_result.evaluated_at == evaluated_at


def test_subsequent_monitoring_cycle_saves_alert_changes(
    db_session,
):
    evaluated_at = datetime.now(timezone.utc)

    first_result = make_monitoring_result(evaluated_at)
    first_cycle = save_monitoring_cycle(
        db_session,
        first_result,
    )

    second_result = make_monitoring_result(
        evaluated_at + timedelta(minutes=5),
        alerts=(make_warning_alert(),),
    )

    second_cycle = save_monitoring_cycle(
        db_session,
        second_result,
    )

    assert second_cycle.snapshot_id != first_cycle.snapshot_id
    assert second_cycle.change_report is not None
    assert second_cycle.change_report.new_count == 1
    assert second_cycle.saved_change_count == 1

    saved_changes = get_alert_changes(
        db_session,
        previous_snapshot_id=first_cycle.snapshot_id,
        current_snapshot_id=second_cycle.snapshot_id,
    )

    assert len(saved_changes) == 1
    assert saved_changes[0].change_type.value == "new"


def test_monitoring_cycle_rolls_back_snapshot_when_change_save_fails(
    db_session,
    monkeypatch,
):
    from app.database.services import monitoring as monitoring_service

    evaluated_at = datetime.now(timezone.utc)

    first_result = make_monitoring_result(evaluated_at)
    first_cycle = save_monitoring_cycle(
        db_session,
        first_result,
    )

    second_result = make_monitoring_result(
        evaluated_at + timedelta(minutes=5),
        alerts=(make_warning_alert(),),
    )

    def fail_saving_changes(*args, **kwargs):
        raise RuntimeError("Simulated change persistence failure")

    monkeypatch.setattr(
        monitoring_service,
        "save_alert_changes",
        fail_saving_changes,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated change persistence failure",
    ):
        save_monitoring_cycle(db_session, second_result)

    latest = get_latest_monitoring_snapshot(db_session)

    assert latest is not None
    snapshot_id, saved_result = latest

    assert snapshot_id == first_cycle.snapshot_id
    assert saved_result.evaluated_at == evaluated_at


def test_sqlite_monitoring_cycle_acquires_write_lock_before_read(
    db_session,
    test_engine,
):
    statements = []

    def capture_sql(
        connection,
        cursor,
        statement,
        parameters,
        context,
        executemany,
    ):
        statements.append(statement.strip().upper())

    event.listen(
        test_engine,
        "before_cursor_execute",
        capture_sql,
    )

    try:
        result = make_monitoring_result(
            datetime.now(timezone.utc)
        )

        save_monitoring_cycle(db_session, result)

    finally:
        event.remove(
            test_engine,
            "before_cursor_execute",
            capture_sql,
        )

    assert statements[0] == "BEGIN IMMEDIATE"

    first_select = next(
        index
        for index, statement in enumerate(statements)
        if statement.startswith("SELECT")
    )

    assert statements.index("BEGIN IMMEDIATE") < first_select


def test_monitoring_cycle_rejects_session_with_active_transaction(
    db_session,
):
    result = make_monitoring_result(
        datetime.now(timezone.utc)
    )

    # Start a transaction before calling the service.
    db_session.execute(
        __import__("sqlalchemy").text("SELECT 1")
    )

    with pytest.raises(
        RuntimeError,
        match="without an active transaction",
    ):
        save_monitoring_cycle(db_session, result)

    db_session.rollback()


def test_monitoring_cycle_rejects_duplicate_timestamp_without_saving(
    db_session,
):
    evaluated_at = datetime.now(timezone.utc)

    first_result = make_monitoring_result(evaluated_at)

    first_cycle = save_monitoring_cycle(
        db_session,
        first_result,
    )

    duplicate_result = make_monitoring_result(
        evaluated_at,
        alerts=(make_warning_alert(),),
    )

    with pytest.raises(
        ValueError,
        match="current snapshot must be later than previous snapshot",
    ):
        save_monitoring_cycle(db_session, duplicate_result)

    latest = get_latest_monitoring_snapshot(db_session)

    assert latest is not None
    snapshot_id, saved_result = latest

    assert snapshot_id == first_cycle.snapshot_id
    assert saved_result.evaluated_at == evaluated_at


def test_monitoring_cycle_rejects_out_of_order_timestamp_without_saving(
    db_session,
):
    evaluated_at = datetime.now(timezone.utc)

    first_result = make_monitoring_result(
        evaluated_at + timedelta(minutes=10)
    )

    first_cycle = save_monitoring_cycle(
        db_session,
        first_result,
    )

    earlier_result = make_monitoring_result(
        evaluated_at + timedelta(minutes=5),
        alerts=(make_warning_alert(),),
    )

    with pytest.raises(
        ValueError,
        match="current snapshot must be later than previous snapshot",
    ):
        save_monitoring_cycle(db_session, earlier_result)

    latest = get_latest_monitoring_snapshot(db_session)

    assert latest is not None
    snapshot_id, saved_result = latest

    assert snapshot_id == first_cycle.snapshot_id
    assert saved_result.evaluated_at == first_result.evaluated_at
