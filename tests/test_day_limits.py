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


def test_market_fresh_price_and_retry(dashboard):
    c,provider=dashboard
    request=dict(TICKET,order_type="market")
    for extra in (dict(limit_cents=1),dict(day=True),dict(account="live"),dict(order_type="live")):
        assert c.post(URL,json={**request,**extra}).status_code==422
    preview=c.post(URL,json=request)
    assert preview.status_code==200,preview.text
    action=dict(CONFIRM,id=preview.json()["id"])
    assert c.get(BASE+"/orders").json()==[]
    provider.get_option_chain.return_value=chain(2.95)
    receipt=c.post(URL,json=action).json()
    assert receipt["state"]=="simulated_fill" and float(receipt["fill_credit"])==1.85
    assert receipt["order_type"]=="market"
    assert c.post(URL,json=action).json()==receipt
    assert c.get(BASE+"/orders?fills_only=true").json()==[receipt]
    assert provider.get_option_chain.call_count==2


def test_market_rechecks_size_and_risk(dashboard):
    c,provider=dashboard
    request=dict(TICKET,order_type="market")
    denied=c.post(URL,json=dict(request,quantity=3))
    assert denied.status_code==409 and "excessive_maximum_loss" in denied.text
    key=c.post(URL,json=request).json()["id"]
    provider.get_option_chain.return_value=chain(size=0)
    assert c.post(URL,json=dict(CONFIRM,id=key)).status_code==409
    assert c.get(BASE+"/orders").json()==[]


@pytest.mark.parametrize("terms",[dict(order_type="market"),dict(day=True,limit_cents=10)])
def test_research_requires_explicit_confirmation(dashboard,terms):
    c,provider=dashboard
    provider.get_option_chain.return_value=chain(1.20)
    preview=c.post(URL,json=dict(TICKET,**terms))
    assert preview.status_code==200,preview.text
    row=preview.json()
    assert row["research_only"] and row["quote"]["expected_net_pnl"]<0
    assert c.post(URL,json=dict(CONFIRM,id=row["id"])).status_code==409
    assert c.post(BASE+"/orders/"+row["id"],json=CONFIRM).status_code==409
    assert c.get(BASE+"/orders").json()==[]
    confirmation=dict(action="confirm_paper_research",id=row["id"])
    fill=c.post(URL,json=confirmation).json()
    assert fill["state"]=="simulated_fill" and fill["research_only"]
    assert c.post(URL,json=confirmation).json()==fill
    assert provider.get_option_chain.call_count==2


def test_positive_preview_cannot_silently_turn_research(dashboard):
    c,provider=dashboard
    key=c.post(URL,json=dict(TICKET,order_type="market")).json()["id"]
    provider.get_option_chain.return_value=chain(1.20)
    assert c.post(URL,json=dict(action="confirm_paper_research",id=key)).status_code==409
    assert c.post(URL,json=dict(CONFIRM,id=key)).status_code==409
    assert not c.get(BASE+"/orders").json()


def test_reported_manual_history(dashboard, db_session):
    from uuid import uuid4

    c, provider = dashboard
    owner = owner_key(app.dependency_overrides[get_current_user]())
    url = BASE + "/orders?"
    entry = {"state": "manual_fill"}
    outcome = {"result": "max_profit", "gross_pnl": 30}
    record(db_session, owner, "paper_order", "open", AT, entry)
    record(db_session, "a"*64, "paper_outcome", "open", AT, outcome)
    for _ in range(20):
        key = str(uuid4())
        record(db_session, owner, "paper_order", key, AT, dict(entry, id=key))
        record(db_session, owner, "paper_outcome", key, AT, outcome)
    db_session.commit()
    assert c.get(url+"active_only=true").json() == [entry]
    reports = c.get(url+"reported_only=true").json()
    assert len(reports) == 20 and all(r["outcome"] == outcome for r in reports)
    assert c.get(url+"fills_only=true&offset=20").json() == [entry]
    assert c.get(url+"active_only=true&reported_only=true").status_code == 422
    assert c.post(URL, json=dict(action="mark", id=key)).status_code == 409
    provider.get_option_chain.assert_not_called()


def test_reported_check_requires_paired_evidence(db_session, monkeypatch):
    from app.services import spread_review
    monkeypatch.setattr(connection, "SessionLocal", lambda: nullcontext(db_session))
    owner = "b"*64
    report = dict(source="user_reported", review=dict(check="qqq_bear_call_cushion_v1"))
    for who, key, result in [(owner,"one","max_profit"), ("a"*64,"two","max_loss")]:
        record(db_session, who, "paper_outcome", key, AT, dict(report,result=result))
    assert not spread_review.enabled(owner)
    record(db_session, owner, "paper_outcome", "two", AT, dict(report,result="max_loss"))
    assert spread_review.enabled(owner)
    record(db_session, owner, "paper_outcome", "two", AT+timedelta(seconds=1), {})
    assert not spread_review.enabled(owner)
