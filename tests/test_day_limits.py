from contextlib import nullcontext
from datetime import datetime, timedelta

import pytest

from app.api.routes import paper
from app.api.auth import get_current_user
from app.main import app
from app.services import ticket_broker
from app.database import connection
from app.database.repositories.research import owner_key, record
from tests.test_paper_orders import desk, api_client, chain, TICKET, AT, BASE, CONFIRM

URL = "/dashboard/paper"


@pytest.fixture
def dashboard(desk, monkeypatch):
    client, provider = desk
    monkeypatch.setenv("DASHBOARD_ORIGIN", "https://test.invalid")
    monkeypatch.setattr(ticket_broker, "authorized", lambda _:True)
    client.headers.update({"origin":"https://test.invalid", "x-dashboard":"paper"})
    return client, provider


def submit(client, provider, limit=195, bid=3.):
    preview = client.post(URL, json=dict(TICKET, limit_cents=limit, day=True))
    assert preview.status_code == 200, preview.text
    key = preview.json()["id"]
    provider.get_option_chain.return_value = chain(bid)
    response = client.post(URL, json=dict(CONFIRM,id=key))
    assert response.status_code == 200, response.text
    return response.json()


def test_day_crosses_later(dashboard):
    c, provider = dashboard
    row = submit(c, provider)
    assert row["state"] == "working" and row["limit_credit"] == "1.95"
    assert c.get(BASE+"/working").json() == [row]
    assert c.get(BASE+"/orders").json() == [row]
    assert c.get(BASE+"/orders?fills_only=true").json() == []
    provider.get_option_chain.return_value = chain(3.1)
    fill = c.post(URL, json=dict(id=row["id"], action="recheck")).json()
    assert fill["state"] == "simulated_fill"
    assert c.post(URL, json=dict(id=row["id"], action="cancel_day")).json() == fill
    assert c.get(BASE+"/working").json() == []
    assert c.get(BASE+"/orders").json() == [fill]


def test_price_can_move_inside_limit(dashboard):
    c, provider = dashboard
    result = submit(c, provider, 180, 2.95)
    assert result["state"] == "simulated_fill" and float(result["fill_credit"]) == pytest.approx(1.85)


def test_cancel_and_owner(dashboard, monkeypatch):
    c, provider = dashboard
    row = submit(c, provider)
    action = dict(id=row["id"], action="cancel_day")
    with monkeypatch.context() as m:
        m.setitem(app.dependency_overrides,get_current_user,lambda:{"iss":"other","sub":"other"})
        assert c.get(BASE+"/working").json() == []
        assert c.post(URL, json=action).status_code == 404
    assert c.post(URL, json=action).json()["state"] == "cancelled"
    assert c.post(URL, json=dict(CONFIRM,id=row["id"])).json()["state"] == "cancelled"
    assert provider.get_option_chain.call_count == 2


def test_session_expiry(dashboard, monkeypatch):
    c, provider = dashboard
    row = submit(c, provider)
    monkeypatch.setattr(paper, "clock", lambda:datetime.fromisoformat(row["day_end"]))
    assert c.get(BASE+"/working").json()[0]["state"] == "expired"
    assert c.post(URL,json=dict(id=row["id"],action="recheck")).json()["state"] == "expired"
    assert provider.get_option_chain.call_count == 2


def test_stream_match(dashboard, db_session, monkeypatch):
    c, provider = dashboard
    submit(c, provider)
    owner = owner_key(app.dependency_overrides[get_current_user]())
    monkeypatch.setattr(connection,"SessionLocal",lambda:nullcontext(db_session))
    sample = chain(3.1)
    paper.match_scanned_chain(owner, sample.model_copy(update={"as_of":AT-timedelta(minutes=1)}))
    assert len(c.get(BASE+"/working").json()) == 1
    monkeypatch.setattr(paper, "clock", lambda:AT+timedelta(seconds=2))
    from tests.test_discovery_intraday import freeze
    freeze(monkeypatch, AT+timedelta(seconds=2))
    paper.match_scanned_chain(owner, sample.model_copy(update={"as_of":AT+timedelta(seconds=1)}))
    assert len(c.get(BASE+"/orders?fills_only=true").json()) == 1
    assert provider.get_option_chain.call_count == 2


def test_manual(dashboard, db_session):
    c, _ = dashboard
    owner = owner_key(app.dependency_overrides[get_current_user]())
    record(db_session,owner,"paper_order","manual",AT,{"state":"manual_fill","source":"user_reported"})
    db_session.commit()
    assert c.get(BASE+"/orders?fills_only=true").json()[0]["state"] == "manual_fill"
