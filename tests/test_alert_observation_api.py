"""Exact identity and source attribution through all alert read routes."""

from dataclasses import replace
from datetime import timedelta

import pytest
from sqlalchemy import event, insert, update

from app.database.models import (
    MonitoringSnapshotRecord,
    PortfolioAlertLifecycleRecord,
    PortfolioAlertRecord,
)
from app.database.repositories.monitoring import save_monitoring_snapshot
from app.database.repositories.observations import get_open_alert_observations
from app.database.services.lifecycle import (
    acknowledge_portfolio_alert,
    get_observed_alert,
)
from app.database.services.monitoring import save_monitoring_cycle
from app.monitoring.models import AlertCategory
from tests.test_alert_api import (
    BASE_TIME,
    api_client,
    create_alert,
    create_alert_collection,
    make_alert,
    make_result,
)
from tests.test_historical_observations import (
    evidence,
    make_result as evidence_result,
)

URL = "/api/v1/alerts"
KEY = {"category": "risk_limit", "metric": "max_delta"}


def test_distinct_scopes_and_verbatim_history(api_client, db_session):
    alerts = [
        replace(
            make_alert(metric),
            alert_id=str(index),
            category=category,
            underlying_symbol=symbol,
            position_id=position,
            observed_value=float(index),
        )
        for index, (category, metric, symbol, position) in enumerate([
            (AlertCategory.RISK_LIMIT, "max_delta", "", ""),
            (AlertCategory.RISK_LIMIT, "max_delta", "XYZ", None),
            (AlertCategory.RISK_LIMIT, "max_delta", "XYZ", "P"),
            (AlertCategory.RISK_LIMIT, "max_delta", "XYZ", "p"),
            (AlertCategory.RISK_LIMIT, "max_delta", "XYZ", " P "),
            (AlertCategory.RISK_LIMIT, " max_delta ", " XYZ ", "P"),
            (AlertCategory.EXPIRATION, "Expiration proximity", "XYZ", " P "),
            (AlertCategory.EXPIRATION, "Expiration proximity", "XYZ", "P"),
        ])
    ]
    save_monitoring_cycle(db_session, make_result(BASE_TIME, *alerts))
    page = api_client.get(URL).json()
    assert page["total"] == len(alerts)
    for alert in alerts:
        params = dict(
            category=alert.category.value,
            metric=alert.metric,
            underlying_symbol=alert.underlying_symbol or "",
            position_id=alert.position_id or "",
        )
        row, = api_client.get(URL + "/history", params=params).json()
        assert row["observed_value"] == alert.observed_value
        assert row in page["items"]
        assert api_client.get(f"{URL}/{row['lifecycle_id']}").json() == row


@pytest.mark.parametrize("field", ["metric", "underlying_symbol", "position_id"])
def test_blank_scope_never_redirects_to_portfolio(api_client, db_session, field):
    create_alert(db_session, make_alert())
    response = api_client.get(URL + "/history", params={**KEY, field: "  "})
    assert response.status_code == 422


@pytest.mark.parametrize("corruption", ["missing", "duplicate", "same_time"])
def test_invalid_source_fails_closed_on_every_route(
    api_client, db_session, corruption
):
    episode = create_alert(db_session, make_alert())
    other = replace(make_alert(), alert_id="other", observed_value=999.0)
    if corruption == "missing":
        db_session.execute(update(PortfolioAlertRecord).values(metric="wrong"))
    elif corruption == "same_time":
        save_monitoring_snapshot(db_session, make_result(BASE_TIME, other))
    else:
        db_session.add(PortfolioAlertRecord(
            snapshot_id=1, alert_id=other.alert_id, category="risk_limit",
            metric=other.metric, severity="warning", message="duplicate",
            created_at=BASE_TIME, observed_value=999.0, position_id="",
        ))
    db_session.commit()
    for suffix, params in [("", {}), (f"/{episode}", {}), ("/history", KEY)]:
        response = api_client.get(URL + suffix, params=params)
        assert response.status_code == 500
        assert response.json() == {
            "detail": "Alert lifecycle has missing or ambiguous observation data"
        }
        assert not db_session.in_transaction()


def test_acknowledged_retained_source_after_unavailability(api_client, db_session):
    key = ("risk_limit", "max_delta", "", "")
    at = BASE_TIME.replace(microsecond=123456)
    alert = make_alert()
    save_monitoring_cycle(db_session, evidence_result(at, [alert], [evidence(key)]))
    with db_session.begin():
        original, = get_open_alert_observations(db_session)
    acknowledge_portfolio_alert(db_session, original.lifecycle_id, "operator", at)
    save_monitoring_cycle(db_session, evidence_result(
        at + timedelta(seconds=1), [], [evidence(key, "unavailable")]
    ))
    episode, source = get_observed_alert(db_session, original.lifecycle_id)
    assert source == original
    assert source.evaluated_at == at
    assert source.alert.created_at == BASE_TIME
    row = api_client.get(f"{URL}/{episode.id}").json()
    assert row["status"] == "acknowledged"
    assert row["alert_created_at"] == "2026-12-05T10:00:00Z"
    assert row["last_seen_at"] == "2026-12-05T10:00:00.123456Z"


@pytest.mark.parametrize("history", [False, True])
def test_bounded_reads_for_large_inventories(api_client, db_session, history):
    if history:
        times = [BASE_TIME + timedelta(seconds=i * 2) for i in range(1050)]
        db_session.execute(insert(MonitoringSnapshotRecord), [
            dict(id=i, evaluated_at=t, alert_count=1, warning_count=1,
                 critical_count=0, info_count=0, has_completeness=False)
            for i, t in enumerate(times, 1)
        ])
        db_session.execute(insert(PortfolioAlertRecord), [
            dict(**KEY, snapshot_id=i, alert_id="test", severity="warning",
                 created_at=t, observed_value=i, message="historical")
            for i, t in enumerate(times, 1)
        ])
        db_session.execute(insert(PortfolioAlertLifecycleRecord), [
            dict(**KEY, underlying_symbol="", position_id="", status="resolved",
                 first_seen_at=t, last_seen_at=t, resolved_at=t + timedelta(seconds=1))
            for t in times
        ])
        db_session.commit()
    else:
        create_alert_collection(db_session, 100)

    counts = []
    engine = db_session.get_bind()

    def capture(conn, cursor, statement, parameters, context, many):
        counts.append(len(parameters))

    event.listen(engine, "before_cursor_execute", capture)
    try:
        if history:
            response = api_client.get(URL + "/history", params=KEY)
        else:
            response = api_client.get(URL, params={"limit": 100})
    finally:
        event.remove(engine, "before_cursor_execute", capture)

    assert response.status_code == 200
    if history:
        assert [row["observed_value"] for row in response.json()] == list(range(1, 1051))
        assert len(counts) <= 4
    else:
        assert len(response.json()["items"]) == 100
        assert len(counts) == 3
    assert max(counts) <= 402
