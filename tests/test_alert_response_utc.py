"""The alert wire contract preserves distinct instants across all read routes."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.database.services.lifecycle import acknowledge_portfolio_alert
from app.database.services.monitoring import save_monitoring_cycle
from app.schemas.alerts import AlertResponse
from tests.test_alert_api import BASE_TIME, api_client, make_alert, make_result


URL = "/api/v1/alerts"
FIELDS = (
    "alert_created_at",
    "first_seen_at",
    "last_seen_at",
    "acknowledged_at",
    "resolved_at",
)


def response(**overrides):
    data = dict(
        lifecycle_id=1, category="risk_limit", metric="delta",
        underlying_symbol=None, position_id=None, severity="warning",
        message="Delta limit", observed_value=30, threshold_value=25,
        status="resolved", acknowledged_by="operator",
    )
    data.update(dict.fromkeys(FIELDS, BASE_TIME))
    return AlertResponse.model_validate(data | overrides)


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("invalid", [
    BASE_TIME.replace(tzinfo=None),
    "2026-12-05T10:00:00.000001",
    datetime.min.replace(tzinfo=timezone(timedelta(hours=1))),
])
def test_invalid_instants_rejected(field, invalid):
    with pytest.raises(ValidationError) as exc:
        response(**{field: invalid})
    assert exc.value.errors()[0]["loc"] == (field,)


@pytest.mark.parametrize(("value", "expected"), [
    ("2026-12-06T00:15:00.000001+05:45", "2026-12-05T18:30:00.000001Z"),
    ("2026-12-05T23:59:59.999999-03:30", "2026-12-06T03:29:59.999999Z"),
    (BASE_TIME, "2026-12-05T10:00:00Z"),
    (datetime(2026, 11, 1, 1, 30, tzinfo=ZoneInfo("America/New_York"), fold=0),
     "2026-11-01T05:30:00Z"),
    (datetime(2026, 11, 1, 1, 30, tzinfo=ZoneInfo("America/New_York"), fold=1),
     "2026-11-01T06:30:00Z"),
])
def test_all_fields_normalize_and_round_trip(value, expected):
    item = response(**dict.fromkeys(FIELDS, value))
    wire = item.model_dump(mode="json")
    for field in FIELDS:
        assert getattr(item, field).tzinfo is timezone.utc
        assert wire[field] == expected
    assert AlertResponse.model_validate_json(item.model_dump_json()) == item


def test_episode_instants_survive_refresh_acknowledgment_and_resolution(
    api_client, db_session
):
    local = BASE_TIME.astimezone(timezone(timedelta(hours=-7)))
    alert = replace(make_alert(), created_at=local)
    save_monitoring_cycle(db_session, make_result(local, alert))
    active, = api_client.get(URL).json()["items"]
    assert active["acknowledged_at"] is None
    assert active["resolved_at"] is None
    episode = active["lifecycle_id"]
    detail = f"{URL}/{episode}"
    params = {"category": "risk_limit", "metric": alert.metric}

    def instant(us):
        return local.replace(microsecond=us)

    acknowledge_portfolio_alert(db_session, episode, "operator", instant(1))
    save_monitoring_cycle(
        db_session,
        make_result(instant(3), replace(alert, created_at=instant(2))),
    )
    row, = api_client.get(URL).json()["items"]
    assert row == api_client.get(detail).json()
    assert [row] == api_client.get(URL + "/history", params=params).json()
    assert row["status"] == "acknowledged"
    assert row["resolved_at"] is None

    save_monitoring_cycle(db_session, make_result(instant(4)))
    resolved = api_client.get(detail).json()
    assert [resolved] == api_client.get(URL + "/history", params=params).json()
    assert resolved == {
        **row, "status": "resolved", "resolved_at": "2026-12-05T10:00:00.000004Z",
        "observation": {
            **row["observation"],
            "latest_cycle_at": "2026-12-05T10:00:00.000004Z",
            "is_latest_cycle": False,
        },
    }
    assert resolved["first_seen_at"] == "2026-12-05T10:00:00Z"
    assert resolved["acknowledged_at"] == "2026-12-05T10:00:00.000001Z"
    assert resolved["alert_created_at"] == "2026-12-05T10:00:00.000002Z"
    assert resolved["last_seen_at"] == "2026-12-05T10:00:00.000003Z"
