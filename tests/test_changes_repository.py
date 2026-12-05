
from datetime import datetime, timedelta, timezone

import pytest

from app.database.repositories.changes import (
    get_alert_changes,
    save_alert_changes,
)
from app.database.repositories.monitoring import (
    save_monitoring_snapshot,
)
from app.monitoring.change_detection import (
    compare_monitoring_snapshots,
)
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)


def make_result(
    evaluated_at: datetime,
    alerts: tuple[PortfolioAlert, ...],
) -> PortfolioMonitoringResult:
    """Build a monitoring result with consistent alert counts."""

    critical = sum(
        alert.severity == AlertSeverity.CRITICAL
        for alert in alerts
    )
    warning = sum(
        alert.severity == AlertSeverity.WARNING
        for alert in alerts
    )
    info = sum(
        alert.severity == AlertSeverity.INFO
        for alert in alerts
    )

    return PortfolioMonitoringResult(
        evaluated_at=evaluated_at,
        alert_count=len(alerts),
        critical_count=critical,
        warning_count=warning,
        info_count=info,
        alerts=alerts,
    )


def make_alert(
    alert_id: str,
    metric: str,
    severity: AlertSeverity,
    observed_value: float,
    created_at: datetime,
) -> PortfolioAlert:
    return PortfolioAlert(
        alert_id=alert_id,
        category=AlertCategory.RISK_LIMIT,
        severity=severity,
        metric=metric,
        message=f"{metric} alert",
        observed_value=observed_value,
        threshold_value=1000.0,
        created_at=created_at,
    )


def test_save_and_restore_alert_changes(db_session):
    start = datetime.now(timezone.utc)
    later = start + timedelta(minutes=5)

    previous_result = make_result(
        start,
        (
            make_alert(
                "alert-001",
                "portfolio_delta",
                AlertSeverity.WARNING,
                800.0,
                start,
            ),
        ),
    )

    current_result = make_result(
        later,
        (
            make_alert(
                "alert-002",
                "portfolio_vega",
                AlertSeverity.WARNING,
                700.0,
                later,
            ),
            make_alert(
                "alert-001",
                "portfolio_delta",
                AlertSeverity.CRITICAL,
                1200.0,
                later,
            ),
        ),
    )

    previous_id = save_monitoring_snapshot(
        db_session,
        previous_result,
    )
    current_id = save_monitoring_snapshot(
        db_session,
        current_result,
    )

    report = compare_monitoring_snapshots(
        previous_result,
        current_result,
    )

    saved_count = save_alert_changes(
        db_session,
        previous_id,
        current_id,
        report,
    )

    assert saved_count == report.change_count

    restored = get_alert_changes(
        db_session,
        previous_id,
        current_id,
    )

    assert len(restored) == report.change_count

    assert {
        (change.change_type, change.alert_key)
        for change in restored
    } == {
        (change.change_type, change.alert_key)
        for change in report.changes
    }


@pytest.mark.parametrize(
    ("previous_id", "current_id"),
    [
        (0, 2),
        (1, 0),
        (-1, 2),
        (1, -2),
        (True, 2),
        (1, False),
        (1, 1),
    ],
)
def test_save_changes_rejects_invalid_snapshot_ids(
    db_session,
    previous_id,
    current_id,
):
    start = datetime.now(timezone.utc)
    later = start + timedelta(minutes=5)

    previous_result = make_result(start, ())
    current_result = make_result(later, ())

    report = compare_monitoring_snapshots(
        previous_result,
        current_result,
    )

    with pytest.raises(ValueError):
        save_alert_changes(
            db_session,
            previous_id,
            current_id,
            report,
        )


def test_save_changes_rejects_invalid_report(db_session):
    with pytest.raises(TypeError):
        save_alert_changes(
            db_session,
            1,
            2,
            object(),
        )


def test_save_changes_requires_existing_snapshots(db_session):
    start = datetime.now(timezone.utc)
    later = start + timedelta(minutes=5)

    previous_result = make_result(start, ())
    current_result = make_result(later, ())

    report = compare_monitoring_snapshots(
        previous_result,
        current_result,
    )

    with pytest.raises(
        ValueError,
        match="Both monitoring snapshots",
    ):
        save_alert_changes(
            db_session,
            100,
            200,
            report,
        )


def test_save_changes_rejects_timestamp_mismatch(db_session):
    start = datetime.now(timezone.utc)
    later = start + timedelta(minutes=5)
    even_later = start + timedelta(minutes=10)

    previous_result = make_result(start, ())
    current_result = make_result(later, ())

    previous_id = save_monitoring_snapshot(
        db_session,
        previous_result,
    )
    current_id = save_monitoring_snapshot(
        db_session,
        current_result,
    )

    # This is a valid chronological report, but its current
    # timestamp intentionally does not match the stored snapshot.
    incorrect_current_result = make_result(even_later, ())

    incorrect_report = compare_monitoring_snapshots(
        previous_result,
        incorrect_current_result,
    )

    with pytest.raises(
        ValueError,
        match="timestamp does not match",
    ):
        save_alert_changes(
            db_session,
            previous_id,
            current_id,
            incorrect_report,
        )

    restored = get_alert_changes(
        db_session,
        previous_id,
        current_id,
    )

    assert restored == ()



def test_save_changes_rejects_duplicate_persistence(db_session):
    start = datetime.now(timezone.utc)
    later = start + timedelta(minutes=5)

    previous_result = make_result(start, ())
    current_result = make_result(
        later,
        (
            make_alert(
                "alert-001",
                "portfolio_delta",
                AlertSeverity.WARNING,
                800.0,
                later,
            ),
        ),
    )

    previous_id = save_monitoring_snapshot(
        db_session,
        previous_result,
    )
    current_id = save_monitoring_snapshot(
        db_session,
        current_result,
    )

    report = compare_monitoring_snapshots(
        previous_result,
        current_result,
    )

    save_alert_changes(
        db_session,
        previous_id,
        current_id,
        report,
    )

    # The caller commits the successful transaction.
    db_session.commit()

    # A duplicate insert must violate the unique constraint.
    with pytest.raises(Exception):
        save_alert_changes(
            db_session,
            previous_id,
            current_id,
            report,
        )

    # The caller rolls back the failed transaction.
    db_session.rollback()

    restored = get_alert_changes(
        db_session,
        previous_id,
        current_id,
    )

    assert len(restored) == len(report.changes)
