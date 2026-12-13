from datetime import timedelta

import pytest

from app.database.services.monitoring import save_monitoring_cycle
from app.services.portfolio_monitoring import run_portfolio_monitoring_cycle
from tests.test_alert_api import BASE_TIME, api_client, make_result, make_alert
from tests.test_portfolio_risk_fractional import CUTOFF, STRATEGIES, make_portfolio

URL = "/api/v1/alerts"


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("seconds,metric,severity", [
    (7200, "Expiration proximity", "warning"),
    (3600, "Expiration proximity", "critical"),
    (0, "Expiration reconciliation required", "critical"),
])
def test_portfolio_to_alert_routes(api_client, db_session, strategy, seconds, metric, severity):
    portfolio, market = make_portfolio(strategy)
    run_portfolio_monitoring_cycle(
        db_session, portfolio, market_data=market,
        evaluated_at=CUTOFF - timedelta(seconds=seconds),
    )
    position = portfolio.positions[0]
    params = dict(category="expiration", metric=metric,
                  position_id=position.position_id, underlying_symbol=position.underlying_symbol)
    row, = api_client.get(URL + "/history", params=params).json()
    assert row["severity"] == severity
    assert row["observed_value"] == (seconds or len(position.legs))
    assert row["observation"]["is_current_verified"]
    assert row in api_client.get(URL).json()["items"]
    assert row == api_client.get(f"{URL}/{row['lifecycle_id']}").json()


def test_history_pagination_and_bounds(api_client, db_session):
    for i in range(5):
        items = [make_alert()] if i % 2 == 0 else []
        save_monitoring_cycle(db_session, make_result(BASE_TIME + timedelta(seconds=i), *items))
    params = dict(category="risk_limit", metric="max_delta")
    all_rows = api_client.get(URL + "/history", params=params).json()
    assert len(all_rows) == 3
    for i in range(4):
        assert api_client.get(URL + "/history", params=dict(params, offset=i, limit=1)).json() == all_rows[i:i+1]
    for extra in (dict(limit=101), dict(limit=0), dict(offset=-1), dict(offset=2**63)):
        assert api_client.get(URL + "/history", params={**params, **extra}).status_code == 422
    assert api_client.get(URL, params=dict(offset=2**63)).status_code == 422
    assert api_client.get(f"{URL}/{2**63}").status_code == 422


def test_unavailable_expiration_round_trip(api_client, db_session):
    from app.monitoring.orchestration import build_unified_monitoring_result
    from tests.test_portfolio_expiration_models import make_portfolio, make_position, STATUS

    assessment = make_portfolio(make_position(STATUS.TIMING_UNAVAILABLE))
    result = build_unified_monitoring_result(
        evaluated_at=assessment.evaluated_at, expiration_assessment=assessment
    )
    save_monitoring_cycle(db_session, result)
    item, = [row for row in api_client.get(URL).json()["items"] if row["category"] == "expiration"]
    assert item["metric"] == "Expiration timing unavailable"
    assert item["severity"] == "critical"
    assert item["observation"]["financial_evaluation_available"] is False
