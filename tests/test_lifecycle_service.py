
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app.database.repositories.lifecycle import (
    get_alert_lifecycle_history,
    sync_alert_lifecycle,
)
from app.database.services.lifecycle import (
    acknowledge_portfolio_alert,
    get_alert_lifecycle_details,
    get_alert_lifecycle_history_for_key,
    list_open_alerts,
)
from app.monitoring.models import (
    AlertCategory,
    AlertLifecycleStatus,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)


BASE_TIME = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)
ALERT_KEY = ("risk_limit", "max_delta", "", "")


def make_alert(
    *,
    metric: str = "max_delta",
    severity: AlertSeverity = AlertSeverity.WARNING,
) -> PortfolioAlert:
    return PortfolioAlert(
        alert_id=f"alert-{metric}",
        category=AlertCategory.RISK_LIMIT,
        severity=severity,
        metric=metric,
        message=f"Test alert for {metric}",
        observed_value=30.0,
        threshold_value=25.0,
        underlying_symbol=None,
        position_id=None,
        created_at=BASE_TIME,
    )


def make_result(
    evaluated_at: datetime,
    *alerts: PortfolioAlert,
) -> PortfolioMonitoringResult:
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
        alerts=tuple(alerts),
    )


def test_list_open_alerts_includes_active_and_acknowledged(db_session):
    sync_alert_lifecycle(
        db_session,
        make_result(
            BASE_TIME,
            make_alert(metric="max_delta"),
            make_alert(metric="max_gamma"),
        ),
    )
    db_session.commit()

    records = get_alert_lifecycle_history(
        db_session,
        ALERT_KEY,
    )
    db_session.commit()

    acknowledged_id = records[0].id

    acknowledge_portfolio_alert(
        db_session,
        acknowledged_id,
        "nodeadmin",
        BASE_TIME + timedelta(minutes=1),
    )

    alerts = list_open_alerts(db_session)

    assert len(alerts) == 2
    assert {alert.status for alert in alerts} == {
        AlertLifecycleStatus.ACTIVE,
        AlertLifecycleStatus.ACKNOWLEDGED,
    }


def test_list_open_alerts_can_filter_by_status(db_session):
    sync_alert_lifecycle(
        db_session,
        make_result(
            BASE_TIME,
            make_alert(metric="max_delta"),
            make_alert(metric="max_gamma"),
        ),
    )
    db_session.commit()

    record = get_alert_lifecycle_history(
        db_session,
        ALERT_KEY,
    )[0]
    db_session.commit()

    acknowledge_portfolio_alert(
        db_session,
        record.id,
        "nodeadmin",
        BASE_TIME + timedelta(minutes=1),
    )

    active = list_open_alerts(
        db_session,
        AlertLifecycleStatus.ACTIVE,
    )
    acknowledged = list_open_alerts(
        db_session,
        AlertLifecycleStatus.ACKNOWLEDGED,
    )

    assert len(active) == 1
    assert active[0].status == AlertLifecycleStatus.ACTIVE

    assert len(acknowledged) == 1
    assert acknowledged[0].status == AlertLifecycleStatus.ACKNOWLEDGED


def test_list_open_alerts_rejects_resolved_status(db_session):
    with pytest.raises(ValueError, match="only supports active"):
        list_open_alerts(
            db_session,
            AlertLifecycleStatus.RESOLVED,
        )


def test_get_alert_lifecycle_details_returns_episode(db_session):
    sync_alert_lifecycle(
        db_session,
        make_result(BASE_TIME, make_alert()),
    )
    db_session.commit()

    record = get_alert_lifecycle_history(
        db_session,
        ALERT_KEY,
    )[0]
    db_session.commit()

    details = get_alert_lifecycle_details(
        db_session,
        record.id,
    )

    assert details is not None
    assert details.id == record.id
    assert details.status == AlertLifecycleStatus.ACTIVE


def test_get_alert_lifecycle_details_returns_none_for_missing_id(
    db_session,
):
    assert get_alert_lifecycle_details(db_session, 999999) is None


def test_get_alert_lifecycle_history_returns_all_episodes(db_session):
    sync_alert_lifecycle(
        db_session,
        make_result(BASE_TIME, make_alert()),
    )
    db_session.commit()

    original = get_alert_lifecycle_history(
        db_session,
        ALERT_KEY,
    )[0]
    db_session.commit()

    resolved_at = BASE_TIME + timedelta(minutes=5)

    sync_alert_lifecycle(
        db_session,
        make_result(resolved_at),
    )
    db_session.commit()

    reappeared_at = BASE_TIME + timedelta(minutes=10)

    sync_alert_lifecycle(
        db_session,
        make_result(reappeared_at, make_alert()),
    )
    db_session.commit()

    history = get_alert_lifecycle_history_for_key(
        db_session,
        ALERT_KEY,
    )

    assert len(history) == 2

    assert history[0].id == original.id
    assert history[0].status == AlertLifecycleStatus.RESOLVED
    assert history[0].resolved_at == resolved_at

    assert history[1].id != original.id
    assert history[1].status == AlertLifecycleStatus.ACTIVE
    assert history[1].first_seen_at == reappeared_at


def test_acknowledge_portfolio_alert_commits_transaction(db_session):
    sync_alert_lifecycle(
        db_session,
        make_result(BASE_TIME, make_alert()),
    )
    db_session.commit()

    record = get_alert_lifecycle_history(
        db_session,
        ALERT_KEY,
    )[0]
    db_session.commit()

    acknowledged_at = BASE_TIME + timedelta(minutes=1)

    acknowledged = acknowledge_portfolio_alert(
        db_session,
        record.id,
        "nodeadmin",
        acknowledged_at,
    )

    assert acknowledged.status == AlertLifecycleStatus.ACKNOWLEDGED
    assert acknowledged.acknowledged_by == "nodeadmin"
    assert acknowledged.acknowledged_at == acknowledged_at
    assert not db_session.in_transaction()

    persisted = get_alert_lifecycle_details(
        db_session,
        record.id,
    )

    assert persisted is not None
    assert persisted.status == AlertLifecycleStatus.ACKNOWLEDGED
    assert persisted.acknowledged_by == "nodeadmin"


def test_repeated_service_acknowledgment_preserves_first_acknowledgment(
    db_session,
):
    sync_alert_lifecycle(
        db_session,
        make_result(BASE_TIME, make_alert()),
    )
    db_session.commit()

    record = get_alert_lifecycle_history(
        db_session,
        ALERT_KEY,
    )[0]
    db_session.commit()

    first_time = BASE_TIME + timedelta(minutes=1)
    second_time = BASE_TIME + timedelta(minutes=2)

    first = acknowledge_portfolio_alert(
        db_session,
        record.id,
        "nodeadmin",
        first_time,
    )
    second = acknowledge_portfolio_alert(
        db_session,
        record.id,
        "another-user",
        second_time,
    )

    assert second.status == AlertLifecycleStatus.ACKNOWLEDGED
    assert second.acknowledged_by == first.acknowledged_by
    assert second.acknowledged_at == first.acknowledged_at


def test_lifecycle_services_reject_sessions_with_active_transactions(
    db_session,
):
    db_session.execute(text("SELECT 1"))

    with pytest.raises(
        RuntimeError,
        match="without an active transaction",
    ):
        list_open_alerts(db_session)

    with pytest.raises(
        RuntimeError,
        match="without an active transaction",
    ):
        get_alert_lifecycle_details(db_session, 1)

    with pytest.raises(
        RuntimeError,
        match="without an active transaction",
    ):
        get_alert_lifecycle_history_for_key(
            db_session,
            ALERT_KEY,
        )

    with pytest.raises(
        RuntimeError,
        match="without an active transaction",
    ):
        acknowledge_portfolio_alert(
            db_session,
            1,
            "nodeadmin",
        )

    db_session.rollback()


def test_failed_acknowledgment_leaves_session_clean(db_session):
    with pytest.raises(ValueError):
        acknowledge_portfolio_alert(
            db_session,
            999999,
            "nodeadmin",
        )

    assert not db_session.in_transaction()
