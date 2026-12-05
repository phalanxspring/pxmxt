
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.database.repositories.lifecycle import (
    acknowledge_alert,
    get_alert_lifecycle,
    get_alert_lifecycle_history,
    sync_alert_lifecycle,
)
from app.monitoring.models import (
    AlertCategory,
    AlertLifecycleStatus,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)


BASE_TIME = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)


def make_alert(
    *,
    metric: str = "max_delta",
    severity: AlertSeverity = AlertSeverity.WARNING,
    underlying_symbol: str | None = None,
    position_id: str | None = None,
) -> PortfolioAlert:
    return PortfolioAlert(
        alert_id=f"alert-{metric}",
        category=AlertCategory.RISK_LIMIT,
        severity=severity,
        metric=metric,
        message=f"Test alert for {metric}",
        observed_value=30.0,
        threshold_value=25.0,
        underlying_symbol=underlying_symbol,
        position_id=position_id,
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


def test_sync_creates_active_lifecycle(db_session):
    result = make_result(BASE_TIME, make_alert())

    changed = sync_alert_lifecycle(db_session, result)
    db_session.commit()

    assert changed == 1

    history = get_alert_lifecycle_history(
        db_session,
        ("risk_limit", "max_delta", "", ""),
    )

    assert len(history) == 1
    assert history[0].status == AlertLifecycleStatus.ACTIVE
    assert history[0].first_seen_at == BASE_TIME
    assert history[0].last_seen_at == BASE_TIME
    assert history[0].acknowledged_at is None
    assert history[0].acknowledged_by is None
    assert history[0].resolved_at is None


def test_sync_updates_last_seen_without_creating_duplicate(
    db_session,
):
    first_time = BASE_TIME
    second_time = BASE_TIME + timedelta(minutes=5)

    sync_alert_lifecycle(
        db_session,
        make_result(first_time, make_alert()),
    )
    db_session.commit()

    changed = sync_alert_lifecycle(
        db_session,
        make_result(second_time, make_alert()),
    )
    db_session.commit()

    assert changed == 1

    history = get_alert_lifecycle_history(
        db_session,
        ("risk_limit", "max_delta", "", ""),
    )

    assert len(history) == 1
    assert history[0].first_seen_at == first_time
    assert history[0].last_seen_at == second_time


def test_acknowledge_active_alert(db_session):
    sync_alert_lifecycle(
        db_session,
        make_result(BASE_TIME, make_alert()),
    )
    db_session.commit()

    history = get_alert_lifecycle_history(
        db_session,
        ("risk_limit", "max_delta", "", ""),
    )
    lifecycle_id = history[0].id

    acknowledged_at = BASE_TIME + timedelta(minutes=1)

    acknowledged = acknowledge_alert(
        db_session,
        lifecycle_id,
        "nodeadmin",
        acknowledged_at,
    )
    db_session.commit()

    assert acknowledged.status == AlertLifecycleStatus.ACKNOWLEDGED
    assert acknowledged.acknowledged_by == "nodeadmin"
    assert acknowledged.acknowledged_at == acknowledged_at


def test_repeated_acknowledgment_preserves_first_user_and_time(
    db_session,
):
    sync_alert_lifecycle(
        db_session,
        make_result(BASE_TIME, make_alert()),
    )
    db_session.commit()

    history = get_alert_lifecycle_history(
        db_session,
        ("risk_limit", "max_delta", "", ""),
    )
    lifecycle_id = history[0].id

    first_time = BASE_TIME + timedelta(minutes=1)
    second_time = BASE_TIME + timedelta(minutes=2)

    first = acknowledge_alert(
        db_session,
        lifecycle_id,
        "nodeadmin",
        first_time,
    )
    db_session.commit()

    second = acknowledge_alert(
        db_session,
        lifecycle_id,
        "another-user",
        second_time,
    )

    assert second.status == AlertLifecycleStatus.ACKNOWLEDGED
    assert second.acknowledged_by == first.acknowledged_by
    assert second.acknowledged_at == first.acknowledged_at


def test_acknowledgment_survives_monitoring_update(db_session):
    sync_alert_lifecycle(
        db_session,
        make_result(BASE_TIME, make_alert()),
    )
    db_session.commit()

    history = get_alert_lifecycle_history(
        db_session,
        ("risk_limit", "max_delta", "", ""),
    )

    acknowledged_at = BASE_TIME + timedelta(minutes=1)

    acknowledge_alert(
        db_session,
        history[0].id,
        "nodeadmin",
        acknowledged_at,
    )
    db_session.commit()

    later_time = BASE_TIME + timedelta(minutes=5)

    sync_alert_lifecycle(
        db_session,
        make_result(
            later_time,
            make_alert(severity=AlertSeverity.CRITICAL),
        ),
    )
    db_session.commit()

    updated = get_alert_lifecycle(
        db_session,
        history[0].id,
    )

    assert updated is not None
    assert updated.status == AlertLifecycleStatus.ACKNOWLEDGED
    assert updated.last_seen_at == later_time
    assert updated.acknowledged_by == "nodeadmin"
    assert updated.acknowledged_at == acknowledged_at


def test_missing_alert_is_resolved(db_session):
    sync_alert_lifecycle(
        db_session,
        make_result(BASE_TIME, make_alert()),
    )
    db_session.commit()

    history = get_alert_lifecycle_history(
        db_session,
        ("risk_limit", "max_delta", "", ""),
    )
    lifecycle_id = history[0].id

    resolved_at = BASE_TIME + timedelta(minutes=5)

    changed = sync_alert_lifecycle(
        db_session,
        make_result(resolved_at),
    )
    db_session.commit()

    assert changed == 1

    resolved = get_alert_lifecycle(db_session, lifecycle_id)

    assert resolved is not None
    assert resolved.status == AlertLifecycleStatus.RESOLVED
    assert resolved.resolved_at == resolved_at


def test_resolution_preserves_acknowledgment_history(db_session):
    sync_alert_lifecycle(
        db_session,
        make_result(BASE_TIME, make_alert()),
    )
    db_session.commit()

    history = get_alert_lifecycle_history(
        db_session,
        ("risk_limit", "max_delta", "", ""),
    )

    acknowledged_at = BASE_TIME + timedelta(minutes=1)

    acknowledge_alert(
        db_session,
        history[0].id,
        "nodeadmin",
        acknowledged_at,
    )
    db_session.commit()

    resolved_at = BASE_TIME + timedelta(minutes=5)

    sync_alert_lifecycle(
        db_session,
        make_result(resolved_at),
    )
    db_session.commit()

    resolved = get_alert_lifecycle(
        db_session,
        history[0].id,
    )

    assert resolved is not None
    assert resolved.status == AlertLifecycleStatus.RESOLVED
    assert resolved.acknowledged_by == "nodeadmin"
    assert resolved.acknowledged_at == acknowledged_at
    assert resolved.resolved_at == resolved_at


def test_reappearing_alert_creates_new_lifecycle_episode(db_session):
    sync_alert_lifecycle(
        db_session,
        make_result(BASE_TIME, make_alert()),
    )
    db_session.commit()

    original = get_alert_lifecycle_history(
        db_session,
        ("risk_limit", "max_delta", "", ""),
    )[0]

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

    history = get_alert_lifecycle_history(
        db_session,
        ("risk_limit", "max_delta", "", ""),
    )

    assert len(history) == 2

    old_episode, new_episode = history

    assert old_episode.id == original.id
    assert old_episode.status == AlertLifecycleStatus.RESOLVED
    assert old_episode.resolved_at == resolved_at

    assert new_episode.id != old_episode.id
    assert new_episode.status == AlertLifecycleStatus.ACTIVE
    assert new_episode.first_seen_at == reappeared_at
    assert new_episode.acknowledged_at is None
    assert new_episode.acknowledged_by is None


def test_duplicate_alert_identity_is_rejected(db_session):
    first = make_alert()
    duplicate = make_alert()

    with pytest.raises(ValueError, match="duplicate alert identity"):
        sync_alert_lifecycle(
            db_session,
            make_result(BASE_TIME, first, duplicate),
        )

    db_session.rollback()

    assert (
        get_alert_lifecycle_history(
            db_session,
            ("risk_limit", "max_delta", "", ""),
        )
        == []
    )


@pytest.mark.parametrize(
    "username",
    ["", " ", "\t"],
)
def test_acknowledgment_rejects_empty_username(
    db_session,
    username,
):
    sync_alert_lifecycle(
        db_session,
        make_result(BASE_TIME, make_alert()),
    )
    db_session.commit()

    history = get_alert_lifecycle_history(
        db_session,
        ("risk_limit", "max_delta", "", ""),
    )

    with pytest.raises(ValueError, match="username"):
        acknowledge_alert(
            db_session,
            history[0].id,
            username,
            BASE_TIME + timedelta(minutes=1),
        )


def test_acknowledgment_rejects_resolved_alert(db_session):
    sync_alert_lifecycle(
        db_session,
        make_result(BASE_TIME, make_alert()),
    )
    db_session.commit()

    history = get_alert_lifecycle_history(
        db_session,
        ("risk_limit", "max_delta", "", ""),
    )

    lifecycle_id = history[0].id

    sync_alert_lifecycle(
        db_session,
        make_result(BASE_TIME + timedelta(minutes=5)),
    )
    db_session.commit()

    with pytest.raises(ValueError, match="resolved"):
        acknowledge_alert(
            db_session,
            lifecycle_id,
            "nodeadmin",
            BASE_TIME + timedelta(minutes=6),
        )


def test_get_missing_lifecycle_returns_none(db_session):
    assert get_alert_lifecycle(db_session, 999999) is None
