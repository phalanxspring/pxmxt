from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.api.auth import get_current_user
from app.api.dependencies import get_db_session
from app.api.routes import paper
from app.main import app
from tests.test_discovery_intraday import freeze, intraday_chain
from tests.test_opportunity_api import api_client
from tests.test_single_discovery import AT

BASE = "/api/v1/paper"
CONFIRM = {"action": "confirm_paper_fill"}
TICKET = dict(symbol="SPY", strategy="bull_put", expiration="2026-12-18",
              long_contract="P90", short_contract="P95", quantity=1)


def chain(bid=3., size=20):
    sample = intraday_chain(AT, 7)
    return sample.model_copy(update={"contracts": [
        q.model_copy(update={"bid": bid, "ask": bid+.1, "bid_size": size})
        if q.contract.contract_symbol == "P95" else q for q in sample.contracts
    ]})


@pytest.fixture
def desk(api_client, monkeypatch, db_session):
    client, provider = api_client
    freeze(monkeypatch, AT)
    monkeypatch.setattr(paper, "clock", lambda: AT)
    monkeypatch.setitem(app.dependency_overrides, get_db_session, lambda: db_session)
    provider.get_option_chain.return_value = chain()
    return client, provider


def preview(client):
    r = client.post(BASE+"/preview", json=TICKET)
    assert r.status_code == 200, r.text
    return BASE+"/orders/"+r.json()["id"]


@pytest.mark.parametrize("bid,state", [(3., "simulated_fill"), (2.95, "cancelled")])
def test_confirm_once(desk, bid, state, monkeypatch):
    client, provider = desk
    url = preview(client)
    assert client.post(url, json={}).status_code == 422
    provider.get_option_chain.return_value = chain(bid)
    result = client.post(url, json=CONFIRM).json()
    assert result["state"] == state
    assert result["quote"]["opening_fees"] == pytest.approx(1.30)
    assert client.post(url, json=CONFIRM).json() == result
    assert provider.get_option_chain.call_count == 2
    assert client.get(BASE+"/orders").json() == [result]
    fills = client.get(BASE+"/orders?fills_only=true").json()
    assert fills == ([result] if state == "simulated_fill" else [])
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: {"sub":"bob","iss":"other"})
    assert client.post(url, json=CONFIRM).status_code == 404
    assert client.get(BASE+"/orders").json() == []


def test_auth():
    with TestClient(app) as client:
        assert client.post(BASE+"/preview", json=TICKET).status_code == 401
        assert client.get(BASE+"/orders").status_code == 401


def test_expiry(desk, monkeypatch):
    client, provider = desk
    url = preview(client)
    monkeypatch.setattr(paper, "clock", lambda: AT+timedelta(seconds=30))
    assert client.post(url, json=CONFIRM).status_code == 409
    assert provider.get_option_chain.call_count == 1


@pytest.mark.parametrize("change", [dict(quantity=11), dict(strategy="short_call"),
                                     dict(account="live"), dict(research_mode=True)])
def test_no_overrides(desk, change):
    client, provider = desk
    assert client.post(BASE+"/preview", json={**TICKET, **change}).status_code == 422
    provider.get_option_chain.assert_not_called()


def test_stale_at_confirmation(desk, monkeypatch):
    client, _ = desk
    url = preview(client)
    monkeypatch.setattr(paper, "clock", lambda: AT+timedelta(seconds=16))
    assert client.post(url, json=CONFIRM).status_code == 409
    assert client.get(BASE+"/orders").json() == []


def test_closed_session(desk, monkeypatch):
    client, provider = desk
    monkeypatch.setattr(paper, "clock", lambda: AT+timedelta(days=1))
    assert client.post(BASE+"/preview", json=TICKET).status_code == 409
    provider.get_option_chain.assert_not_called()


def test_missing_leg_size(desk):
    client, provider = desk
    url = preview(client)
    provider.get_option_chain.return_value = chain(size=0)
    assert client.post(url, json=CONFIRM).status_code == 409
    assert client.get(BASE+"/orders").json() == []
