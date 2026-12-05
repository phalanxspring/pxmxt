
from datetime import datetime, timedelta, timezone

import pytest

from app.database.models import MonitoringSnapshotRecord
from app.database.repositories.monitoring import (
    get_latest_monitoring_snapshot,
    get_latest_monitoring_snapshots,
    get_monitoring_snapshot,
    save_monitoring_snapshot,
)
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)


def make_monitoring_result(
    evaluated_at: datetime,
) -> PortfolioMonitoringResult:
    """Build a representative monitoring result."""

    return PortfolioMonitoringResult(
        evaluated_at=evaluated_at,
        alert_count=2,
        critical_count=1,
        warning_count=1,
        info_count=0,
        alerts=(
            PortfolioAlert(
                alert_id="critical-001",
                category=AlertCategory.RISK_LIMIT,
                severity=AlertSeverity.CRITICAL,
                metric="max_portfolio_loss",
                message="Portfolio loss limit breached",
                observed_value=1200.0,
                threshold_value=1000.0,
                created_at=evaluated_at,
            ),
            PortfolioAlert(
                alert_id="warning-001",
                category=AlertCategory.GREEK_EXPOSURE,
                severity=AlertSeverity.WARNING,
                metric="portfolio_delta",
                message="Delta exposure approaching limit",
                observed_value=850.0,
                threshold_value=1000.0,
                created_at=evaluated_at,
            ),
        ),
    )


def test_save_and_restore_monitoring_snapshot(db_session):
    now = datetime.now(timezone.utc)
    original = make_monitoring_result(now)

    snapshot_id = save_monitoring_snapshot(
        db_session,
        original,
    )

    # Force SQLAlchemy to reload records from SQLite.
    db_session.expire_all()

    restored = get_monitoring_snapshot(
        db_session,
        snapshot_id,
    )

    assert restored is not None
    assert restored.evaluated_at == original.evaluated_at
    assert restored.alert_count == original.alert_count
    assert restored.critical_count == original.critical_count
    assert restored.warning_count == original.warning_count
    assert len(restored.alerts) == 2

    for actual, expected in zip(
        restored.alerts,
        original.alerts,
    ):
        assert actual.alert_id == expected.alert_id
        assert actual.category == expected.category
        assert actual.severity == expected.severity
        assert actual.metric == expected.metric
        assert actual.message == expected.message
        assert actual.observed_value == expected.observed_value
        assert actual.threshold_value == expected.threshold_value
        assert actual.created_at == expected.created_at


def test_snapshot_timestamps_are_restored_as_utc(db_session):
    original_time = datetime(
        2026,
        12,
        4,
        18,
        30,
        tzinfo=timezone(timedelta(hours=-10)),
    )

    original = make_monitoring_result(original_time)

    snapshot_id = save_monitoring_snapshot(
        db_session,
        original,
    )

    # Force SQLAlchemy to reload the timestamp from SQLite.
    db_session.expire_all()

    restored = get_monitoring_snapshot(
        db_session,
        snapshot_id,
    )

    assert restored is not None
    assert restored.evaluated_at.utcoffset() == timedelta(0)
    assert restored.evaluated_at == original_time


def test_missing_snapshot_returns_none(db_session):
    assert get_monitoring_snapshot(db_session, 9999) is None


def test_latest_snapshots_are_newest_first(db_session):
    start = datetime.now(timezone.utc)

    first = make_monitoring_result(start)
    second = make_monitoring_result(
        start + timedelta(minutes=5)
    )

    save_monitoring_snapshot(db_session, first)
    save_monitoring_snapshot(db_session, second)

    latest = get_latest_monitoring_snapshots(
        db_session,
        limit=10,
    )

    assert len(latest) == 2
    assert latest[0].evaluated_at == second.evaluated_at
    assert latest[1].evaluated_at == first.evaluated_at


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_latest_snapshots_reject_invalid_limit(db_session, limit):
    with pytest.raises(ValueError):
        get_latest_monitoring_snapshots(
            db_session,
            limit=limit,
        )


def test_save_rejects_invalid_result(db_session):
    with pytest.raises(TypeError):
        save_monitoring_snapshot(
            db_session,
            object(),
        )


def test_database_enforces_snapshot_count_constraints(db_session):
    record = MonitoringSnapshotRecord(
        evaluated_at=datetime.now(timezone.utc),
        alert_count=2,
        critical_count=1,
        warning_count=0,
        info_count=0,
    )

    db_session.add(record)

    with pytest.raises(Exception):
        db_session.flush()

    db_session.rollback()


def test_get_latest_monitoring_snapshot_returns_id_and_result(
    db_session,
):
    start = datetime.now(timezone.utc)

    first = make_monitoring_result(start)
    second = make_monitoring_result(
        start + timedelta(minutes=5)
    )

    first_id = save_monitoring_snapshot(db_session, first)
    second_id = save_monitoring_snapshot(db_session, second)

    latest = get_latest_monitoring_snapshot(db_session)

    assert latest is not None

    snapshot_id, result = latest

    assert snapshot_id == second_id
    assert snapshot_id != first_id
    assert result.evaluated_at == second.evaluated_at
    assert result.alert_count == second.alert_count


def test_get_latest_monitoring_snapshot_returns_none_when_empty(
    db_session,
):
    assert get_latest_monitoring_snapshot(db_session) is None
