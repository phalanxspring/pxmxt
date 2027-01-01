import asyncio
from contextlib import closing
from datetime import timedelta
import json
import sqlite3
from unittest.mock import AsyncMock

import pytest

from app.api.auth import get_current_user
from app.main import app
from app.services import ai_research as ai, ticket_broker
from app.services.qqq_research import encode
from tests.test_hosted import public
from tests.test_qqq_research import AT


def payload(at=AT):
    return dict(at=at.isoformat(),chain=dict(underlying_price=105,
                contracts=[dict(contract=dict(contract_symbol="PRIVATE"),bid_size=2,ask_size=4,bid=1,ask=1.1)]),
                forecasts=[dict(rank=i,strategy="long_call",legs=[dict(id="PRIVATE",expiry="2026-12-18",side=1)],
                            net_pop=.75,expected_net_pnl=5.,maximum_loss=110.) for i in [1,2]])


def test_three_passes(monkeypatch):
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","192.168.0.1")
    fake=AsyncMock(side_effect=['{"strength":["exposure","uncertain"],"rank":1}',
        '{"concern":["payoff","loss"],"veto":1}','{"rank":2,"focus":"losses"}'])
    monkeypatch.setattr(ai.live_analysis,"_completion",fake)
    rows=ai.features(payload())
    result=asyncio.run(ai.deliberate(rows,{},[]))
    assert result["pick"]==2 and result["veto"]==1 and len(result["rows"])==2
    assert "PRIVATE" not in str(fake.await_args_list)
    assert "analyst" not in fake.await_args_list[1].args[1]["messages"][1]["content"]
    assert 1 not in fake.await_args.args[1]["response_format"]["json_schema"]["schema"]["properties"]["rank"]["enum"]


@pytest.mark.parametrize("raw",['{}','{"rank":true}','{"rank":2}','{"rank":1,"order":true}'])
def test_reject_unknown(monkeypatch,raw):
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","192.168.0.1")
    monkeypatch.setattr(ai.live_analysis,"_completion",AsyncMock(return_value=raw))
    with pytest.raises(ValueError):
        asyncio.run(ai.ask("test","",{},dict(rank=ai.option([0,1]))))


def test_memory(tmp_path):
    slot=int(AT.timestamp())//300
    path=tmp_path/"samples.sqlite"
    with closing(sqlite3.connect(path)) as db:
        db.execute("create table samples(slot integer primary key,payload blob,pairs integer,bs real,crr real,midpoint real)")
        with db:
            db.execute("insert into samples(slot,payload) values(?,?)",(slot,encode(payload())))
        job=ai.plan(tmp_path,AT)
        assert job["kind"]=="review" and job["memory"]["total"]==0
        decision=dict(rows=job["rows"],pick=2)
        assert not ai.write(tmp_path,job,decision,AT.timestamp()+300)
        assert ai.write(tmp_path,job,decision,AT.timestamp()+10)
        ai.write(tmp_path,job,dict(rows=[],pick=0),AT.timestamp()+20)
        follow=dict(at=(AT+timedelta(minutes=5)).isoformat(),prior_slot=slot,
                    marks=[dict(rank=1,midpoint_pnl=-5.),dict(rank=2,midpoint_pnl=3.)])
        with db:
            db.execute("insert into samples(slot,payload) values(?,?)",(slot+1,encode(follow)))
        with closing(ai.ledger(tmp_path)) as memory:
            ai.score(memory,db)
            ai.score(memory,db)
            assert ai.summarize(memory,AT.timestamp()+295)["matched"]==0
            s=ai.summarize(memory,AT.timestamp()+301)
            assert s["matched"]==s["beat_first"]==s["positive"]==1 and s["net"]==3.
    assert len(ai.Research(tmp_path).dashboard()["reviews"])==1


def test_windows():
    assert ai.scheduled(AT)==[]
    assert ("preopen","2026-12-14") in ai.scheduled(AT.replace(hour=14))
    assert ("close","2026-12-14") in ai.scheduled(AT.replace(hour=22))
    assert ("overnight","2026-12-14") in ai.scheduled(AT.replace(day=15,hour=5))
    assert ("weekly","2026-12-11") in ai.scheduled(AT.replace(day=12))


def test_private(public,monkeypatch,tmp_path):
    path="/dashboard/ai-research"
    monkeypatch.setattr(ai.research,"root",tmp_path)
    assert public.get(path).status_code==401
    monkeypatch.setitem(app.dependency_overrides,get_current_user,lambda:{"iss":"test","sub":"owner"})
    monkeypatch.setattr(ticket_broker,"authorized",lambda x:False)
    assert public.get(path).status_code==403
    monkeypatch.setattr(ticket_broker,"authorized",lambda x:True)
    assert "no-store" in public.get(path).headers["cache-control"]
    assert public.post(path,json={}).status_code==405


def test_disabled(tmp_path):
    worker=ai.Research(tmp_path)
    asyncio.run(worker.step())
    assert worker.state=="disabled"
    assert not list(tmp_path.iterdir())


def test_telemetry():
    mock=AsyncMock(return_value={"choices":[{"message":{"content":"confidential"}}],"usage":{"completion_tokens":10}})
    asyncio.run(ai.inference_stats.measured(mock,"",{}))
    report=ai.inference_stats.report()
    assert report["active"]==0 and report["calls"]>=1 and "confidential" not in str(report)


def test_brief(monkeypatch):
    monkeypatch.setattr(ai.discovery_news,"headlines",AsyncMock(return_value=[]))
    monkeypatch.setattr(ai,"ask",AsyncMock(return_value=dict(theme="losses",regime="rising",headline=0,event="policy")))
    report=asyncio.run(ai.process(dict(at=AT.timestamp(),kind="preopen",memory=dict(matched=0),days=30,trend=[])))
    assert report["regime"]==report["event"]=="uncertain"


def test_holdings_giveback(monkeypatch):
    from tests.test_position_watch import make,NOW,w,NS
    rows = []
    for i,pnl in enumerate([20,7,9]):
        at=NOW+timedelta(seconds=15*i)
        data=make(at)
        holding,root,option=data[2][0]
        data[2][0]=(NS(symbol=holding.symbol,asset=holding.asset,quantity=holding.quantity,
                       market_value=holding.market_value,average_price=holding.average_price,unrealized_pnl=pnl),root,option)
        rows=w.evaluate(data,rows,at)["rows"]
    assert rows[0]["signal"]=="close" and rows[0]["metrics"]["declining"]
    assert rows[0]["metrics"]["giveback_pct"]==55
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","192.168.0.1")
    monkeypatch.setattr(w,"time",NS(time=at.timestamp))
    model=AsyncMock(return_value='{"reviews":["close"],"reasons":["trend"]}')
    monkeypatch.setattr(w.live_analysis,"_completion",model)
    asyncio.run(w.review(rows))
    assert rows[0]["ai_reason"]=="trend" and "SPY" not in str(model.await_args)


def test_live_row_binding(monkeypatch):
    from app.services.assessments import Evidence
    rows=[Evidence(rank=i,strategy="long_call",contracts=("X",),net_pop=.6,expected_net_pnl=5,maximum_loss=500)
          for i in [1,2]]
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","192.168.0.1")
    mock=AsyncMock()
    monkeypatch.setattr(ai.live_analysis,"_completion",mock)
    context={"legs":[[0,1],[0,1]],"headlines":[]}
    for notes in [["PE","LP"],["PL"],["bad","PP"]]:
        mock.return_value=json.dumps(dict(focus="net_pop",emphasis="none",preferred_rank=1,compare_rank=2,notes=notes))
        result=asyncio.run(ai.live_analysis.analyze(rows,(),context=context))
        assert ("notes" in result)==(notes==["PE","LP"])


def test_archived_report_worker(monkeypatch,tmp_path):
    worker=ai.Research(tmp_path)
    (tmp_path/"enabled").touch()
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","192.168.0.1")
    monkeypatch.setattr(ai,"RESERVE",0)
    monkeypatch.setattr(ai.discovery_news,"headlines",AsyncMock(return_value=[]))
    monkeypatch.setattr(ai,"plan",lambda *_:dict(kind="preopen",key="test",slot=None,at=AT.timestamp(),
        memory=dict(matched=0),trend=[],days=30))
    monkeypatch.setattr(ai.live_analysis,"_completion",AsyncMock(return_value=json.dumps(
        dict(theme="coverage",regime="uncertain",headline=0,event="uncertain"))))
    asyncio.run(worker.step())
    assert worker.dashboard()["briefs"][0]["theme"]=="coverage"
    (tmp_path/"pause-ai").touch()
    asyncio.run(worker.step())
    assert worker.state=="disabled"


def test_full_scheduler_cycle(tmp_path,monkeypatch):
    root=tmp_path
    (root/"enabled").touch()
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","192.168.0.1")
    slot=int(AT.timestamp())//300
    with closing(sqlite3.connect(root/"samples.sqlite")) as db, db:
        db.execute("create table samples(slot integer primary key,payload blob,pairs integer,bs real,crr real,midpoint real)")
        db.execute("insert into samples(slot,payload) values(?,?)",(slot,encode(payload())))
    job=ai.plan(root,AT)
    monkeypatch.setattr(ai.discovery_news,"headlines",AsyncMock(return_value=[]))
    monkeypatch.setattr(ai.live_analysis,"_completion",AsyncMock(side_effect=[
        '{"strength":["exposure","uncertain"],"rank":1}',
        '{"concern":["payoff","loss"],"veto":1}','{"rank":0,"focus":"coverage"}']))
    result=asyncio.run(ai.process(job))
    assert ai.write(root,job,result,AT.timestamp()+20)
    assert not (ai.plan(root,AT+timedelta(seconds=30)) or {}).get("kind")=="review"
    assert ai.Research(root).dashboard()["reviews"][0]["pick"]==0
    assert ai.plan(root,AT.replace(hour=22))["kind"]=="close"


@pytest.mark.parametrize("kind,mode,age,guard,model,wait", [
    ("overnight","autodown",1,"offline","unreachable",True),
    ("overnight","auto",1,"offline","unreachable",True),
    ("overnight","autodown",26,"offline","unreachable",False),
    ("overnight","monitor",1,"offline","unreachable",False),
    ("overnight","autodown",1,"sessions","unreachable",False),
    ("overnight","autodown",1,"offline","ready",False),
    ("preopen","autodown",1,"offline","unreachable",False),
])
def test_overnight_retry(monkeypatch,tmp_path,kind,mode,age,guard,model,wait):
    from app.services import qwen_power
    worker = ai.Research(tmp_path)
    worker.next_index = worker.next_shadow = float("inf")
    (tmp_path/"enabled").touch()
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","localhost")
    monkeypatch.setattr(ai,"RESERVE",0)
    monkeypatch.setattr(ai,"plan",lambda *_: dict(kind=kind))
    status = dict(mode=mode,guard=guard,model=model)
    monkeypatch.setattr(qwen_power,"load",lambda _: dict(status,at=ai.time.time()-age))
    monkeypatch.setattr(ai.inference_stats,"report",lambda: dict(active=0))
    monkeypatch.setattr(ai,"process",AsyncMock(return_value={}))
    monkeypatch.setattr(ai,"write",lambda *_: True)
    if wait:
        assert asyncio.run(worker.step()) == 55
        ai.process.assert_not_awaited()
        assert worker.last is None
        status.update(model="ready",guard="sessions")
    assert asyncio.run(worker.step()) == 3
    ai.process.assert_awaited_once()
    assert worker.last == kind
