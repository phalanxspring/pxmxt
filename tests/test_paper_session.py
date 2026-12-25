from datetime import datetime, timedelta, timezone, date
from decimal import Decimal
import sqlite3

import pytest
from app.api.auth import get_current_user
from app.api.routes import paper
from app.database.repositories.research import owner_key, record
from app.main import app
from app.services import paper_worker, paper_returns, ticket_broker
from app.services.opportunity_discovery import OpportunityDiscoveryService
from tests.test_day_limits import dashboard, desk, api_client, AT, BASE, URL, CONFIRM, TICKET, chain


def pending(c,provider):
    preview=c.post(URL,json=dict(TICKET,order_type="market",work_until_close=True)).json()
    provider.get_option_chain.return_value=chain(size=0)
    return c.post(URL,json=dict(CONFIRM,id=preview["id"])).json()


def test_wait_then_worker_fill(dashboard,db_session,tmp_path,monkeypatch):
    c,provider=dashboard
    r=pending(c,provider)
    assert r["state"]=="working" and r["order_type"]=="market"
    assert r["waiting_reason"]
    owner=owner_key(app.dependency_overrides[get_current_user]())
    monkeypatch.setattr(ticket_broker,"HOME",tmp_path)
    cursor=paper_worker.step(db_session,lambda:None)
    assert cursor==0
    (tmp_path/"ticket-owner").write_text(owner)
    provider.get_option_chain.return_value=chain(bid=2.95)
    factory=lambda:OpportunityDiscoveryService(provider)
    paper_worker.step(db_session,factory)
    assert provider.get_option_chain.call_count==2
    paper_worker.checked(owner,r["id"],None)
    monkeypatch.setattr(paper_worker,"latest",lambda *a:(-100,None))
    assert paper_worker.step(db_session,factory)>0
    receipt=c.post(URL,json=dict(action="status",id=r["id"])).json()
    assert receipt["state"]=="simulated_fill" and Decimal(receipt["fill_credit"])==Decimal("1.85")
    paper_worker.step(db_session,factory)
    assert provider.get_option_chain.call_count==3
    assert c.post(URL,json=dict(CONFIRM,id=r["id"])).json()==receipt


def test_internal_error_and_cancel(dashboard,monkeypatch):
    c,provider=dashboard
    r=pending(c,provider)
    def unavailable(*a,**kw):
        raise RuntimeError('private message')
    monkeypatch.setattr(paper,'price',unavailable)
    response=c.post(URL,json=dict(action="recheck",id=r["id"]))
    assert response.json()["waiting_reason"]=="INTERNAL ERROR - NO FILL"
    assert "private message" not in response.text
    assert c.get(BASE+"/orders").json()[0]["state"]=="working"
    assert c.post(URL,json=dict(action="cancel_day",id=r["id"])).json()["state"]=="cancelled"
    assert not c.get(BASE+"/working").json()


def test_market_expires_at_close(dashboard,monkeypatch):
    c,provider=dashboard
    r=pending(c,provider)
    monkeypatch.setattr(paper,"clock",lambda:datetime.fromisoformat(r["day_end"]))
    assert c.post(URL,json=dict(action="status",id=r["id"])).json()["state"]=="expired"
    assert c.post(URL,json=dict(action="recheck",id=r["id"])).json()["state"]=="expired"
    assert provider.get_option_chain.call_count==2


def receipt(strategy="bear_call",long=102,short=100,credit="0.60"):
    return dict(state="simulated_fill",ticket=dict(TICKET,symbol="QQQ",quantity=2,strategy=strategy),
                fill_credit=credit,processed_at=AT.isoformat(),
                final_quote=dict(long_strike=long,short_strike=short,opening_fees=2.6))


@pytest.mark.parametrize('terms,spot,pnl',[
    ((),99,"117.40"),((),101,"-82.60"),((),103,"-282.60"),
    (("bull_put",100,102,"0.60"),101,"-82.60"),
    (("bear_put",102,100,"-0.60"),99,"277.40"),
    (("bull_call",100,102,"-0.60"),99,"-122.60")])
def test_spread_cashflows(terms,spot,pnl):
    assert paper_returns.expiration_pnl(receipt(*terms),Decimal(spot))==Decimal(pnl)


def test_returns_across_pages_and_owners(dashboard,db_session,monkeypatch,tmp_path):
    c,provider=dashboard
    owner=owner_key(app.dependency_overrides[get_current_user]())
    day=date(2026,12,18)
    now=datetime(2026,12,19,tzinfo=timezone.utc)
    monkeypatch.setattr(paper,"clock",lambda:now)
    for i in range(21):
        record(db_session,owner,"paper_order",str(i),AT,receipt())
    record(db_session,"a"*64,"paper_order","other",AT,receipt())
    record(db_session,owner,"paper_order","cancel",AT,dict(receipt(),state="cancelled"))
    record(db_session,owner,"paper_order","manual",AT,dict(receipt(),state="manual_fill"))
    record(db_session,owner,"paper_outcome","manual",AT,dict(result="max_loss",gross_pnl=-100))
    record(db_session,owner,"paper_outcome","manual",AT+timedelta(seconds=1),dict(result="max_profit",gross_pnl=120))
    db_session.commit()
    missing=paper_returns.report(db_session,owner,day,day,now,tmp_path)
    assert missing["simulated"] is None and missing["unresolved"]==21
    with sqlite3.connect(tmp_path/'strike-v1.sqlite') as db:
        db.execute("create table closes(day text,price real,received real)")
        db.execute("insert into closes values(?,?,?)",(str(day),101,now.timestamp()))
    lookup=paper_returns.closes
    monkeypatch.setattr(paper_returns,"closes",lambda root,*a:lookup(tmp_path,*a))
    result=c.get(BASE+f'/returns?start={day}&end={day}').json()
    assert result["simulated"]==-1734.6 and result["manual"]==120
    assert result["metrics"]["simulated"]["losses"]==21
    assert result["days"][0]["simulated_total"]==-1734.6
    assert c.get(BASE+'/returns?start=2026-12-19&end=2026-12-18').status_code==422
    assert c.get(BASE+'/returns?start=2026-12-19&end=2026-12-19').json()["days"]==[]
    provider.get_option_chain.assert_not_called()
