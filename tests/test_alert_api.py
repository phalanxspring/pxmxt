from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db_session
from app.database.services.lifecycle import acknowledge_portfolio_alert
from app.database.services.monitoring import save_monitoring_cycle
from app.main import app
from app.monitoring.models import (
    AlertCategory,
    AlertLifecycleStatus,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)


BASE_TIME = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)


@pytest.fixture
def api_client(db_session):
    """Use the isolated test database for API requests."""

    def override_get_db_session():
        yield db_session

    app.dependency_overrides[get_db_session] = override_get_db_session

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()


def make_alert(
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


def create_alert(db_session, alert: PortfolioAlert | None = None) -> int:
    """Persist one alert and return its lifecycle ID."""

    save_monitoring_cycle(
        db_session,
        make_result(
            BASE_TIME,
            *( [alert] if alert is not None else [] ),
        ),
    )

    from app.database.repositories.lifecycle import (
        get_alert_lifecycle_history,
    )

    records = get_alert_lifecycle_history(
        db_session,
        (
            AlertCategory.RISK_LIMIT.value,
            alert.metric if alert is not None else "max_delta",
            "",
            "",
        ),
    )
    db_session.commit()

    return records[0].id


def test_health_endpoint(api_client):
    response = api_client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_list_alerts_returns_alert_details(api_client, db_session):
    alert = make_alert()

    save_monitoring_cycle(
        db_session,
        make_result(BASE_TIME, alert),
    )

    response = api_client.get("/api/v1/alerts")

    assert response.status_code == 200

    payload = response.json()

    assert payload["total"] == 1
    assert payload["limit"] == 50
    assert payload["offset"] == 0
    assert len(payload["items"]) == 1

    item = payload["items"][0]

    assert item["category"] == "risk_limit"
    assert item["metric"] == "max_delta"
    assert item["severity"] == "warning"
    assert item["message"] == "Test alert for max_delta"
    assert item["observed_value"] == 30.0
    assert item["threshold_value"] == 25.0
    assert item["status"] == "active"
    assert item["first_seen_at"] == BASE_TIME.isoformat().replace(
        "+00:00",
        "Z",
    )


def test_list_alerts_returns_latest_severity(api_client, db_session):
    first_alert = make_alert(
        severity=AlertSeverity.WARNING,
    )

    save_monitoring_cycle(
        db_session,
        make_result(BASE_TIME, first_alert),
    )

    updated_at = BASE_TIME + timedelta(minutes=5)

    updated_alert = make_alert(
        severity=AlertSeverity.CRITICAL,
    )

    save_monitoring_cycle(
        db_session,
        make_result(updated_at, updated_alert),
    )

    response = api_client.get("/api/v1/alerts")

    assert response.status_code == 200

    item = response.json()["items"][0]

    assert item["severity"] == "critical"
    assert item["last_seen_at"] == updated_at.isoformat().replace(
        "+00:00",
        "Z",
    )


def test_list_alerts_filters_by_status(api_client, db_session):
    alert = make_alert()

    lifecycle_id = create_alert(db_session, alert)

    acknowledge_portfolio_alert(
        db_session,
        lifecycle_id,
        "api-test-user",
        BASE_TIME + timedelta(minutes=1),
    )

    response = api_client.get(
        "/api/v1/alerts",
        params={"status": "acknowledged"},
    )

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["status"] == "acknowledged"
    assert (
        response.json()["items"][0]["acknowledged_by"]
        == "api-test-user"
    )

    active_response = api_client.get(
        "/api/v1/alerts",
        params={"status": "active"},
    )

    assert active_response.status_code == 200
    assert active_response.json()["total"] == 0


def test_list_alerts_supports_pagination(api_client, db_session):
    save_monitoring_cycle(
        db_session,
        make_result(
            BASE_TIME,
            make_alert("max_delta"),
            make_alert("max_gamma"),
        ),
    )

    first_page = api_client.get(
        "/api/v1/alerts",
        params={"limit": 1, "offset": 0},
    )

    second_page = api_client.get(
        "/api/v1/alerts",
        params={"limit": 1, "offset": 1},
    )

    assert first_page.status_code == 200
    assert second_page.status_code == 200

    assert first_page.json()["total"] == 2
    assert second_page.json()["total"] == 2
    assert len(first_page.json()["items"]) == 1
    assert len(second_page.json()["items"]) == 1

    first_id = first_page.json()["items"][0]["lifecycle_id"]
    second_id = second_page.json()["items"][0]["lifecycle_id"]

    assert first_id != second_id


def test_list_alerts_rejects_resolved_status(api_client):
    response = api_client.get(
        "/api/v1/alerts",
        params={"status": "resolved"},
    )

    assert response.status_code == 422


def test_get_alert_returns_details(api_client, db_session):
    lifecycle_id = create_alert(
        db_session,
        make_alert(),
    )

    response = api_client.get(
        f"/api/v1/alerts/{lifecycle_id}",
    )

    assert response.status_code == 200

    item = response.json()

    assert item["lifecycle_id"] == lifecycle_id
    assert item["metric"] == "max_delta"
    assert item["severity"] == "warning"
    assert item["status"] == "active"


def test_get_alert_returns_404_for_missing_id(api_client):
    response = api_client.get("/api/v1/alerts/999999")

    assert response.status_code == 404
    assert response.json()["detail"] == "Alert lifecycle not found"


def test_get_alert_history_returns_resolved_and_reappeared_episodes(
    api_client,
    db_session,
):
    alert = make_alert()

    save_monitoring_cycle(
        db_session,
        make_result(BASE_TIME, alert),
    )

    resolved_at = BASE_TIME + timedelta(minutes=5)

    save_monitoring_cycle(
        db_session,
        make_result(resolved_at),
    )

    reappeared_at = BASE_TIME + timedelta(minutes=10)

    save_monitoring_cycle(
        db_session,
        make_result(reappeared_at, alert),
    )

    response = api_client.get(
        "/api/v1/alerts/history",
        params={
            "category": "risk_limit",
            "metric": "max_delta",
        },
    )

    assert response.status_code == 200

    history = response.json()

    assert len(history) == 2

    assert history[0]["status"] == "resolved"
    assert history[0]["resolved_at"] is not None
    assert history[0]["last_seen_at"] == BASE_TIME.isoformat().replace(
        "+00:00",
        "Z",
    )

    assert history[1]["status"] == "active"
    assert history[1]["resolved_at"] is None
    assert history[1]["first_seen_at"] == reappeared_at.isoformat().replace(
        "+00:00",
        "Z",
    )


def test_get_alert_history_requires_valid_category(api_client):
    response = api_client.get(
        "/api/v1/alerts/history",
        params={
            "category": "not_a_category",
            "metric": "max_delta",
        },
    )

    assert response.status_code == 422
