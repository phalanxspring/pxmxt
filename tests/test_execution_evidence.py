import asyncio
from contextlib import closing
from datetime import datetime,timezone,timedelta
import json
import sqlite3
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock

import pytest

from app.analytics.nq_research import Leg, Quote, candidates, study
from app.services import execution_evidence as e, flow_stream, ai_research

AT=datetime(2026,12,16,15,tzinfo=timezone.utc)
DAY=str(AT.date())
T=int(AT.timestamp())
NAME="QQQ   261216C00600000"


def test_capture_and_retention(tmp_path,monkeypatch):
    m=flow_stream.Monitor()
    m.research_names=(NAME,"INVALID")
    for name in ("QQQ",NAME,"INVALID","other"):
        m.books[name].append((T,1,2,4,5))
    m.futures["/NQ"].append((T,100,30))
    m.futures["/ES"].append((T-1,10,20))
    row=e.capture(m,T+.5)
    assert set(json.loads(row[1]))=={"/NQ","QQQ",NAME}
    assert json.loads(e.capture(m,T+1)[1])=={}
    monkeypatch.setattr(e,"RESERVE",0)
    e.flush(tmp_path,[(T-e.RETENTION-5,"{}")],T-e.RETENTION-5)
    e.flush(tmp_path,[row,row],T)
    with closing(e.read(tmp_path/e.FILE)) as db:
        assert db.execute("select * from seconds").fetchall()==[row]


def test_no_repeated_or_skewed_fills():
    legs=[("a",1),("b",-1)]
    assert e.cross(legs,{"a":(T,1,2),"b":(T-4,4,5)},True) is None
    assert e.cross(legs,{"a":(T,1,2),"b":(T,4,5)},False,T) is None
    assert e.fast_path(T,legs,2,{T+1:{"a":(T+.5,1,2),"b":(T+.5,4,5)},
        T+4:{"a":(T+3,4,5),"b":(T+3,3,4)}})==[3,198]


def record(t,bid,rank=1):
    quote=Obj(contract=Obj(contract_symbol=NAME,underlying_symbol="QQQ",multiplier=100),
              bid=bid,ask=bid+.1,bid_size=1,ask_size=1,quote_timestamp=t)
    return t,Obj(contracts=[quote],underlying_symbol="QQQ",underlying_price=600),[
        dict(legs=[dict(id=NAME,side=1)],commission=.65,rank=rank,
             strategy="long_call",net_pop=.6,expected_net_pnl=4,maximum_loss=100)]


def test_match_and_missing():
    r=e.evaluate(DAY,[record(AT,1),record(AT+timedelta(minutes=5),1.5)],{})
    assert r[0]["path"]=={"5":36.7}
    assert r[1]["path"]=={}
    with pytest.raises(ValueError):
        e.evaluate(DAY,[record(AT,1)]*2,{})


def test_no_same_day_lookahead():
    days={}
    for i in range(4):
        days[str(i)]=[dict(at=i,strategy=str(n),regime="up",pop=.8,ev=2,credit=30,
            risk=100,rank=n,path={"15":n if i<3 else -n}) for n in (1,2)]
    assert e.validate(days)==dict(days=1,skipped=0,eligible=1,paired=1,baseline=-1,challenger=-2)
    days["3"][1]["path"].clear()
    assert e.validate(days)["paired"]==0


def test_local_queue(tmp_path,monkeypatch):
    with closing(sqlite3.connect(tmp_path/"samples.sqlite")) as db,db:
        db.execute("create table samples(attempted,slot,payload)")
        db.execute("insert into samples values(?,?,1)",(AT.isoformat(),T//300))
    monkeypatch.setattr(e.qqq_history,"target",lambda _:AT.date())
    monkeypatch.setattr(e.history_options,"samples",lambda *_:[record(AT,1)])
    assert e.step(tmp_path,AT)==4
    assert e.step(tmp_path,AT)==900
    assert e.report(tmp_path)["pending"]==1
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","192.168.0.1")
    ask=AsyncMock(return_value={"concern":"coverage"})
    monkeypatch.setattr(ai_research,"ask",ask)
    asyncio.run(e.review(tmp_path))
    assert e.report(tmp_path)["review"]=={"concern":"coverage"}
    assert NAME not in str(ask.await_args)


def test_nq_selection_and_latency():
    legs=[Leg("a","/NQH27",400,"put",99),Leg("b","/NQH27",400,"put",89)]
    def q(t,p):
        return Quote(t,p,p+.25,1,1,True)
    assert not candidates(2,"/NQH27",q(2,101),legs,{"a":q(2,8),"b":q(1,2)})
    rows=[dict(future="/NQH27",contracts=[vars(x) for x in legs])]
    for t in range(8):
        books={name:vars(q(t,p)) for name,p in [("/NQH27",101+t),("a",8 if t<5 else 5),("b",2)]}
        rows.append(dict(now=t,books=books))
    results=list(study(map(json.dumps,rows)))
    assert {x["ms"] for x in results if x["event"]=="paper exit"}=={0,100,250,500,1000}

def test_skip_is_not_an_observed_win():
    days={str(i):[dict(at=i,strategy="bear_call",regime="up",pop=.75,ev=2,credit=25,
                     risk=75,rank=1,path={"15":-5})] for i in range(4)}
    v=e.validate(days)
    assert v["skipped"]==v["paired"]==1 and v["challenger"]==0
