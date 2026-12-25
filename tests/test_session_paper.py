import asyncio
from contextlib import closing
from datetime import date
from unittest.mock import AsyncMock

import pytest

from app.services import session_paper as p
from app.analytics.session_paper import Contract,screen
from app.market_calendar import MarketCalendar,get_market_session

DAY=date(2026,12,16)
SESSION=get_market_session(MarketCalendar.NYSE,DAY)
T=SESSION.market_open.timestamp()+60
END=SESSION.market_close.timestamp()
A="QQQ   261216C00601000"
B="QQQ   261216C00602000"


def books(now=T):
    return [Contract(A,601,"call",1.3,1.32,.10,now,10),
            Contract(B,602,"call",1,1.02,.10,now,10)]


def candidate():
    return screen("QQQ",SESSION,T,600,T,books())["bear_call"]


def test_screen():
    x=candidate()
    assert x["cash"]==28 and x["cost"]==6.6 and x["risk"]==78.6
    assert x["gain"]==21.4 and x["pop"]>=.6
    assert not screen("QQQ",SESSION,T,600,T-20,books())
    assert not screen("NDX",SESSION,T,600,T,books())
    assert not screen("QQQ",SESSION,END-900,600,END-900,books(END-900))
    assert not screen("QQQ",SESSION,T,600,T,books(T-16))


def open_case(root):
    with closing(p.ledger(root)) as db:
        for i in range(2):
            with db:
                db.execute("insert into scans values(?,?,?,'started',NULL)",(str(DAY),"QQQ",i))
            p.finish(db,str(DAY),"QQQ",i,{"bear_call":candidate()},{"bear_call":"include"},T,END)
        assert db.execute("select count(*) from trials").fetchone()[0]==1


def quotes(t,ask):
    return {s:dict(symbol=s,realtime=True,quote=dict(quoteTime=int(t*1000),bidPrice=b,
            askPrice=a,bidSize=1,askSize=1)) for s,b,a in [(A,ask-.01,ask),(B,1,1.01)]}


@pytest.mark.parametrize("ask,reason,net",[(1.1,"profit target",11.4),(1.5,"protective stop",-28.6)])
def test_persistent_exits(tmp_path,ask,reason,net):
    open_case(tmp_path)
    calls=[]
    def fetch(names):
        calls.append(names)
        return quotes(T+19,ask)
    p.watch(tmp_path,T+20,fetch,lambda:T+20)
    p.watch(tmp_path,T+21,fetch,lambda:T+21)
    assert calls==[[A,B]]
    report=p.report(tmp_path)
    assert report["net"]==net and report["trades"][0]["reason"]==reason
    assert len(report["rows"])==16
    with closing(p.ledger(tmp_path)) as db:
        assert p.prior(db,str(DAY),"QQQ")==[]
        assert p.prior(db,"2026-12-17","QQQ")[0][1]==1


def test_delayed_no_fill_and_close(tmp_path):
    open_case(tmp_path)
    stale=quotes(T+10,1.1)
    stale[A]["realtime"]=False
    p.watch(tmp_path,T+10,lambda names:stale,lambda:T+10)
    p.watch(tmp_path,T+11,lambda names:pytest.fail("duplicate"),lambda:T+11)
    assert p.report(tmp_path)["trades"][0]["reason"]=="open"
    p.watch(tmp_path,END-899,lambda names:quotes(END-900,1.2),lambda:END-899)
    assert p.report(tmp_path)["trades"][0]["reason"]=="session close"


def test_missing_close(tmp_path):
    open_case(tmp_path)
    p.watch(tmp_path,END)
    report=p.report(tmp_path)
    assert report["net"]==0 and report["trades"][0]["reason"]=="unresolved"
    assert all(x["rate"] is None for x in report["rows"])


def test_unavailable_model_blocks_entry(tmp_path):
    with closing(p.ledger(tmp_path)) as db:
        for answers,now in (({},T),({"bear_call":"skip"},T),({"bear_call":"include"},T+16)):
            p.finish(db,str(DAY),"QQQ",1,{"bear_call":candidate()},answers,now,END)
        assert not db.execute("select * from trials").fetchall()


def test_index_reject_delayed_and_am():
    raw=dict(symbol="$NDX",underlying=dict(symbol="$NDX",quoteTime=T*1000),
             underlyingPrice=600,status="SUCCESS",isDelayed=False,putExpDateMap={})
    row=dict(symbol="NDXP  261216C00601000",optionRoot="NDXP",nonStandard=False,mini=False,
             multiplier=100,putCall="CALL",settlementType="P",daysToExpiration=0,strikePrice=601,
             volatility=12,quoteTimeInLong=T*1000,bid=1,ask=1.02,bidSize=1,askSize=1)
    raw["callExpDateMap"]={str(DAY)+":0":{"601.0":[row]}}
    assert p.ndx_books(raw,DAY)[2][0].eligible("NDX",DAY,T)
    with pytest.raises(ValueError):
        p.ndx_books(dict(raw,isDelayed=True),DAY)
    row["optionRoot"]="NDX"
    with pytest.raises(ValueError):
        p.ndx_books(raw,DAY)


def test_wrong_root_is_excluded(tmp_path,monkeypatch):
    monkeypatch.setattr(p,"snapshot",lambda *_:(600,T,books()))
    monkeypatch.setattr(p,"time",type("Clock",(),{"time":lambda:T}))
    ask=AsyncMock(return_value={"bear_call":"include"})
    monkeypatch.setattr(p.ai,"ask",ask)
    for _ in range(2):
        asyncio.run(p.scan(tmp_path,"NDX",SESSION,1))
    assert not ask.await_count  # QQQ contracts cannot qualify as NDXP.


def test_qwen_approval_persists_once(tmp_path,monkeypatch):
    monkeypatch.setattr(p,"time",type("Clock",(),{"time":lambda:T+80}))
    monkeypatch.setattr(p,"snapshot",lambda *_:(600,T+80,books(T+80)))
    ask=AsyncMock(return_value={"bear_call":"include"})
    monkeypatch.setattr(p.ai,"ask",ask)
    for _ in range(2):
        asyncio.run(p.scan(tmp_path,"QQQ",SESSION,1))
    assert ask.await_count==1 and A not in str(ask.await_args)
    assert p.report(tmp_path)["trades"][0]["reason"]=="open"
