"""Evidence must follow the exact episode, independently of page contents."""

from dataclasses import replace
from datetime import timedelta

import pytest

from app.database.services.lifecycle import acknowledge_portfolio_alert
from app.database.services.monitoring import save_monitoring_cycle
from app.monitoring.completeness import FINANCIAL_AVAILABILITY_KEY
from app.monitoring.models import AlertCategory
from tests.test_alert_api import BASE_TIME, api_client, make_alert
from tests.test_historical_observations import evidence, identity, make_result

URL = "/api/v1/alerts"
ALERT = make_alert()
KEY = identity(ALERT)
AVAILABLE = evidence(FINANCIAL_AVAILABILITY_KEY, "cleared")


def cycle(session, index, alerts=(), entries=(), legacy=False):
    at = BASE_TIME + timedelta(microseconds=index)
    save_monitoring_cycle(session, make_result(at, alerts, entries, legacy=legacy))


def detail(client, episode=1):
    response = client.get(f"{URL}/{episode}")
    assert response.status_code == 200
    return response.json()


def test_acknowledged_observation_retained_then_refreshed(api_client, db_session):
    cycle(db_session, 1, [ALERT], [evidence(KEY), AVAILABLE])
    acknowledge_portfolio_alert(db_session, 1, "operator", BASE_TIME + timedelta(microseconds=1))
    first = detail(api_client)
    assert first["observation"]["is_current_verified"]
    cycle(db_session, 2, entries=[evidence(KEY, "unavailable")])
    row = detail(api_client)
    assert row["observed_value"] == first["observed_value"]
    assert row["last_seen_at"] == first["last_seen_at"]
    assert row["observation"] == {
        "observed_at": first["last_seen_at"],
        "last_verified_at": first["last_seen_at"],
        "source_state": "evaluated",
        "latest_cycle_at": "2026-12-05T10:00:00.000002Z",
        "latest_state": "unavailable",
        "latest_condition_cleared": False,
        "financial_evaluation_available": None,
        "resolution_confirmed": False,
        "is_latest_cycle": False,
        "is_current_verified": False,
    }
    assert api_client.get(URL).json()["items"] == [row]
    params = dict(category=KEY[0], metric=KEY[1])
    assert api_client.get(URL + "/history", params=params).json() == [row]
    cycle(db_session, 3, [replace(ALERT, observed_value=41)], [evidence(KEY), AVAILABLE])
    refreshed = detail(api_client)
    assert refreshed["observed_value"] == 41
    assert refreshed["observation"]["is_current_verified"]
    assert refreshed["observation"]["last_verified_at"] == refreshed["last_seen_at"]


@pytest.mark.parametrize("mode", ["unavailable", "not_evaluated", "absent", "legacy"])
def test_new_episode_is_not_proof_of_evaluation(api_client, db_session, mode):
    entries = [AVAILABLE]
    if mode not in ("absent", "legacy"):
        entries.append(evidence(KEY, mode))
    cycle(db_session, 1, [ALERT], entries, legacy=mode == "legacy")
    info = detail(api_client)["observation"]
    assert info["source_state"] == {
        "absent": "not_evaluated", "legacy": None,
    }.get(mode, mode)
    assert info["is_latest_cycle"]
    assert not info["is_current_verified"]
    assert info["last_verified_at"] is None


def test_clearance_belongs_to_resolved_episode(api_client, db_session):
    cycle(db_session, 1, [ALERT], [evidence(KEY), AVAILABLE])
    cycle(db_session, 2, entries=[evidence(KEY), AVAILABLE])
    retained = detail(api_client)["observation"]
    assert retained["latest_state"] == "evaluated"
    assert not retained["latest_condition_cleared"]
    assert not retained["is_current_verified"]
    cycle(db_session, 3, entries=[evidence(KEY, "cleared"), AVAILABLE])
    assert detail(api_client)["observation"]["latest_condition_cleared"]
    cycle(db_session, 4, [ALERT], [evidence(KEY), AVAILABLE])
    old, new = api_client.get(
        URL + "/history", params=dict(category=KEY[0], metric=KEY[1])
    ).json()
    assert old["observation"]["resolution_confirmed"]
    assert not old["observation"]["latest_condition_cleared"]
    assert not old["observation"]["is_current_verified"]
    assert not new["observation"]["resolution_confirmed"]
    assert new["observation"]["is_current_verified"]


def test_off_page_diagnostic_prevents_financial_success(api_client, db_session):
    diagnostic = make_alert(FINANCIAL_AVAILABILITY_KEY[1])
    cycle(db_session, 1, [ALERT, diagnostic], [
        evidence(KEY), evidence(FINANCIAL_AVAILABILITY_KEY)
    ])
    for offset in range(2):
        row, = api_client.get(URL, params={"limit": 1, "offset": offset}).json()["items"]
        info = row["observation"]
        assert info["is_latest_cycle"]
        assert info["latest_state"] == "evaluated"
        assert info["financial_evaluation_available"] is False
        assert not info["is_current_verified"]


def test_missing_financial_manifest_is_unknown(api_client, db_session):
    cycle(db_session, 1, [ALERT], [evidence(KEY)])
    info = detail(api_client)["observation"]
    assert info["financial_evaluation_available"] is None
    assert not info["is_current_verified"]


def test_exact_position_state_and_independent_expiration(api_client, db_session):
    first = replace(ALERT, underlying_symbol="XYZ", position_id="P")
    second = replace(first, alert_id="other", position_id=" P ")
    expiry = replace(
        first, alert_id="expiry", category=AlertCategory.EXPIRATION,
        metric="Expiration proximity",
    )
    cycle(db_session, 1, [first, second, expiry], [
        evidence(identity(first)), evidence(identity(second), "unavailable"),
        evidence(identity(expiry)), evidence(FINANCIAL_AVAILABILITY_KEY),
    ])
    rows = api_client.get(URL).json()["items"]
    by_key = {(r["metric"], r["position_id"]): r["observation"] for r in rows}
    assert by_key[(first.metric, "P")]["latest_state"] == "evaluated"
    assert by_key[(first.metric, " P ")]["latest_state"] == "unavailable"
    assert by_key[(expiry.metric, "P")]["is_current_verified"]
    assert by_key[(expiry.metric, "P")]["financial_evaluation_available"] is False


def test_later_legacy_cycle_does_not_clear_or_refresh(api_client, db_session):
    cycle(db_session, 1, [ALERT], [evidence(KEY), AVAILABLE])
    cycle(db_session, 2, legacy=True)
    row = detail(api_client)
    assert row["status"] == "active"
    info = row["observation"]
    assert info["source_state"] == "evaluated"
    assert info["latest_state"] is None
    assert info["financial_evaluation_available"] is None
    assert not info["latest_condition_cleared"]
    assert not info["is_current_verified"]


def test_same_instant_different_snapshot_is_not_current(api_client, db_session):
    from app.database.repositories.monitoring import save_monitoring_snapshot

    cycle(db_session, 1, [ALERT], [evidence(KEY), AVAILABLE])
    at = BASE_TIME + timedelta(microseconds=1)
    save_monitoring_snapshot(db_session, make_result(at, (), [AVAILABLE]))
    db_session.commit()
    info = detail(api_client)["observation"]
    assert info["latest_cycle_at"] == info["observed_at"]
    assert info["latest_state"] == "not_evaluated"
    assert not info["is_latest_cycle"]
    assert not info["is_current_verified"]


def test_unified_unavailability_diagnostic_is_not_financial_success(
    api_client, db_session
):
    from app.monitoring.orchestration import build_unified_monitoring_result
    from tests.test_portfolio_expiration_models import make_portfolio

    assessment = make_portfolio()
    result = build_unified_monitoring_result(
        evaluated_at=assessment.evaluated_at, expiration_assessment=assessment,
        financial_unavailable_reason="No portfolio report",
    )
    save_monitoring_cycle(db_session, result)
    diagnostic, = api_client.get(URL).json()["items"]
    assert diagnostic["metric"] == FINANCIAL_AVAILABILITY_KEY[1]
    info = diagnostic["observation"]
    assert info["latest_state"] == "evaluated"
    assert info["financial_evaluation_available"] is False
    assert not info["is_current_verified"]
