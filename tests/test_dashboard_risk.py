from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api.auth import get_current_user
from app.api.dependencies import get_db_session
from app.data.options import OptionContract
from app.main import app
from app.services.dashboard_risk import Mark, publish_risk
from tests.support.market_quality import standard_contract_metadata
from tests.test_account_research import OWNER, PATH, SYMBOL, T, USER, fake, sync
from tests.test_portfolio_risk_fractional import permissive_limits

URL = PATH + "/risk"


def publish(session, at=T, **kwargs):
    contract = OptionContract(contract_symbol=SYMBOL, underlying_symbol="SPY", option_type="call",
                              strike=100, expiration=datetime(2026, 12, 11).date(),
                              metadata=standard_contract_metadata("SPY"))
    mark = Mark(observed_at=T, spot=100, volatility=.25, risk_free_rate=.04, dividend_yield=0)
    args = dict(contracts={SYMBOL: contract}, marks={SYMBOL: mark},
                limits=permissive_limits(max_abs_delta=1, max_stress_loss=1))
    return publish_risk(session, OWNER, "main", at=at, **{**args, **kwargs})


def test_archived_risk(db_session, monkeypatch):
    sync(db_session, fake())
    report = publish(db_session)
    assert 0 < report.net_delta < 100 and report.net_gamma > 0
    assert report.positions[0].valuation_expiry_at.isoformat() == "2026-12-11T21:00:00+00:00"
    assert report.total_max_loss == pytest.approx(245)
    assert report.coverage_complete and not report.execution_allowed
    assert len(report.shocks) == 2
    assert any(c.observed is not None and c.observed > 1 and c.limit == 1 for c in report.checks)
    db_session.commit()
    with TestClient(app) as client:
        assert client.get(URL).status_code == 401
        monkeypatch.setitem(app.dependency_overrides, get_db_session, lambda: db_session)
        monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: dict(USER, sub="bob"))
        assert client.get(URL).status_code == 404
        monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: USER)
        assert client.get(URL).json() == report.model_dump(mode="json")
        db_session.rollback()
        sync(db_session, fake(), T + timedelta(seconds=1))
        assert client.get(URL).status_code == 404


@pytest.mark.parametrize("changes", [dict(marks={}), dict(contracts={}), dict(limits=None),
                                      dict(at=T + timedelta(seconds=61)), dict(at=T-timedelta(seconds=1))])
def test_incomplete_inputs(db_session, changes):
    sync(db_session, fake())
    with pytest.raises(ValueError):
        publish(db_session, **changes)


@pytest.mark.parametrize("offset", [-61, 1])
def test_contract_timestamp(db_session, offset):
    sync(db_session, fake())
    mark = Mark(observed_at=T+timedelta(seconds=offset), spot=100, volatility=.25,
                risk_free_rate=.04, dividend_yield=0)
    with pytest.raises(ValueError, match="mark time"):
        publish(db_session, marks={SYMBOL: mark})


@pytest.mark.parametrize("maximum", [None, 500])
def test_unlimited_loss_preserved(db_session, maximum):
    client = fake()
    entry = client.get_account.return_value.json.return_value["securitiesAccount"]["positions"][0]
    entry.update(longQuantity=0, shortQuantity=1)
    sync(db_session, client)
    report = publish(db_session, limits=permissive_limits(max_total_max_loss=maximum, max_stress_loss=1))
    assert report.total_max_loss is None and report.unlimited_risk_positions == 1
    assert report.positions[0].quantity == -1 and report.net_delta < 0
    assert any(c.state == "structurally_unbounded" for c in report.checks) == (maximum is not None)
