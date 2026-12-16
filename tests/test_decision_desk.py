import asyncio
from contextlib import closing
from datetime import timedelta
import json
import sqlite3
from unittest.mock import AsyncMock

import numpy as np
import pytest

from app.analytics import desk_models as m
from app.analytics.american import american_price
from app.analytics.pricing import black_scholes
from app.analytics.ranking import dollar_score
from app.api.auth import get_current_user
from app.main import app
from app.services import decision_desk as desk, desk_evidence as e, qqq_research, ticket_broker
from tests.test_hosted import public
from tests.test_qqq_research import AT
from tests.test_opportunity_api import make_chain


def sample(at=AT):
    chain = make_chain("QQQ").model_dump(mode="json")
    chain["as_of"] = at.isoformat()
    names = {}
    for q in chain["contracts"]:
        q["contract"]["expiration"] = str(at.date())
        q["quote_timestamp"] = at.isoformat()
        names[q["contract"]["contract_symbol"]] = q
    legs = [dict(id=k,side=s,entry=names[k]["bid" if s<0 else "ask"],
                 expiry=str(at.date()),multiplier=100,time=at.isoformat())
            for k,s in [("C105",1),("C100",-1)]]
    row = dict(rank=1,strategy="bear_call",contracts=["C105","C100"],legs=legs,commission=0,
               net_pop=.6,expected_net_pnl=2.,maximum_loss=410.)
    return dict(chain=chain,forecasts=[row],at=at.isoformat(),spot_time=at.isoformat(),
                policy=qqq_research.POLICY.model_dump(mode="json"))


def test_absolute_score_and_pricing_benchmark():
    assert dollar_score(20)>dollar_score(10)>dollar_score(0)==50
    assert dollar_score(-10)<50
    for kind in ["call","put"]:
        args = kind,100,101,.25,.22,.04
        assert m.lattice(*args)==pytest.approx(american_price(*args),abs=1e-8)
        assert m.lattice(*args)>=black_scholes(*args).price-.025
        g = m.sensitivities(*args)
        assert len(g)==11 and g["gamma"]>0 and all(np.isfinite(list(g.values())))
    args = "call",100,101,.25,.22,.04
    assert m.lattice(*args,[(.12,2)]) < m.lattice(*args)
    with pytest.raises(ValueError):
        m.lattice(*args,[(.26,2)])


def test_tail_and_paths():
    assert m.tail([-10,-4,1,2],.625)["es"]==8
    assert m.tail(np.full(100,-10))["es"]==10
    assert m.regime([.001]*5) is None
    assert m.regime([.001]*8)["rising"]>.5
    paths = m.paths(100,.1,.2,.01,8)
    for prices in paths.values():
        assert prices.mean()==pytest.approx(100.1,abs=.55)
    assert np.array_equal(paths["Bates"],m.paths(100,.1,.2,.01,8)["Bates"])


def test_calibration_censored():
    obs = dict(symbol="QQQ",strategy="bear_call",status="filled",start=0,resolved=45,slippage=2)
    rows = [obs]*99+[dict(obs,status="cancelled",resolved=10),dict(obs,resolved=500)]
    assert e.executions(rows,100)["bear_call"]["rates"]["60"] is None
    rows.append(dict(obs,status="cancelled",resolved=70))
    rates = e.executions(rows,100)["bear_call"]["rates"]
    assert rates["60"]["rate"]==.99 and rates["300"] is None


def test_capture_score_and_review(tmp_path,monkeypatch):
    (tmp_path/"enabled").touch()
    monkeypatch.setattr(desk,"RESERVE",0)
    slot = int(AT.timestamp())//300
    with closing(sqlite3.connect(tmp_path/"samples.sqlite")) as src,src:
        src.execute("CREATE TABLE samples(slot INTEGER,payload BLOB)")
        src.execute("INSERT INTO samples VALUES(?,?)",(slot,qqq_research.encode(sample())))
    now = AT+timedelta(seconds=65)
    key,body = desk.tick(tmp_path,now)
    assert body["rows"] and not desk.tick(tmp_path,now)
    row = body["rows"][0]
    assert row["failures"] and row["adjusted"] is None
    assert len(row["scenarios"])==4 and row["es"]<=410.01
    assert e.settlement(row,99)==pytest.approx(90)
    assert e.settlement(row,107)==pytest.approx(-410)
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","192.168.0.1")
    fake = AsyncMock(side_effect=['{"rank":0,"factor":"uncertain"}','{"veto":1,"concern":"tail"}'])
    monkeypatch.setattr(desk.ai.live_analysis,"_completion",fake)
    answer = asyncio.run(desk.committee(body))
    assert answer["comparison"]==0 and fake.await_count==2
    for call in fake.await_args_list:
        assert "C105" not in str(call) and "qwen/qwen3-14b" in str(call)
    desk.save(tmp_path,key,answer)
    watch = dict(running=True,state="open",at=now.timestamp(),rows=[])
    view = desk.report(tmp_path,now.timestamp(),watch,500,0)
    assert view["portfolio"]["before"]["es"]==0 and not view["execution_allowed"]
    assert view["decision"]=="No qualifying trade"
    assert desk.report(tmp_path,now.timestamp(),dict(watch,skipped=1),500,0)["portfolio"] is None
    assert desk.report(tmp_path,now.timestamp()+400,watch,500,0)["state"]=="historical"
    with closing(desk.ledger(tmp_path)) as db,db:
        assert not e.validation(db)
        db.execute("UPDATE studies SET close=99")
        assert e.validation(db)["pnl"]==pytest.approx(90)
        assert not e.calibration(db,body["day"])
        assert list(e.calibration(db,"2026-12-15").values())[0]["days"]==1


def test_private(public,monkeypatch,tmp_path):
    path="/dashboard/decision-desk"
    monkeypatch.setattr(qqq_research.collector,"root",tmp_path)
    assert public.get(path).status_code==401
    monkeypatch.setitem(app.dependency_overrides,get_current_user,lambda:{"iss":"test","sub":"owner"})
    monkeypatch.setattr(ticket_broker,"authorized",lambda x:False)
    assert public.get(path).status_code==403
    monkeypatch.setattr(ticket_broker,"authorized",lambda x:True)
    result=public.get(path)
    assert "no-store" in result.headers["cache-control"]
    assert result.json()["execution_allowed"] is False
    assert public.get(path+"?budget=-1").status_code==422
    assert public.post(path,json={}).status_code==405


def test_local_inputs_and_rolls(tmp_path):
    now = AT.isoformat()
    curve = dict(as_of=now,symbol="QQQ",rates=[[1,.04],[3,.05]],
                 dividends=[[(AT+timedelta(days=1)).isoformat(),.5]])
    (tmp_path/"qqq-carry.json").write_text(json.dumps(curve))
    assert e.carry(tmp_path,AT-timedelta(minutes=1)) is None
    rate,dividends = e.terms(e.carry(tmp_path,AT),2/365,0)
    assert rate==pytest.approx(.045) and dividends[0][1]==.5
    x = dict(at=now,previous_at=(AT-timedelta(minutes=5)).isoformat(),price=105,previous=100)
    (tmp_path/"qqq-breadth.json").write_text(json.dumps({"VXN":x,"MSFT":x,"XXX":x}))
    assert e.expanded(tmp_path,AT)["up"]==1
    assert not e.expanded(tmp_path,AT+timedelta(minutes=2))["indices"]
    lo = dict(kind="call",strike=100,units=-100,expiry="2026-12-14",mark=2,width=.1)
    book = [lo,dict(lo,strike=101,units=100,mark=1.4)]
    later = dict(rank=2,strategy="bear_call",cash=80,risk=20,es=19,size=2,failures=[],
                 expiry="2026-12-15")
    assert e.roll_options(book,[later])[0]["net"]==pytest.approx(10)
    assert not e.roll_options(book+[lo],[later])


def test_peer_risk_and_history_gaps(tmp_path):
    from app.services.operations import connect
    from app.services.market_context import SYMBOLS
    rng=np.random.default_rng(27)
    with closing(connect(tmp_path)) as db,db:
        for i in range(120):
            data={name:[100+rng.normal(),i*300+30] for name in ("QQQ",*SYMBOLS)}
            db.execute("INSERT INTO frames VALUES(?,?)",(i,json.dumps(data)))
    latest,peers=e.peers(tmp_path,119,119*300+90)
    assert peers is not None and latest["count"]==4
    assert e.peers(tmp_path,50,50*300+90)[1] is None
    book=[dict(kind="peer",root="SPY",units=10,mark=100)]
    trade=[dict(kind="put",units=100,iv=.2,mark=1,rate=0,strike=100,t=.01)]
    risk=m.portfolio(100,book,trade,1,1,peers)
    assert risk["before"]["es"]>0 and risk["after"]["es"]>=risk["after"]["var"]


def test_full_set_and_stale_rejection(tmp_path):
    slot=int(AT.timestamp())//300
    frame=sample()
    frame["forecasts"]=[dict(frame["forecasts"][0],rank=i) for i in range(1,26)]
    with closing(desk.ledger(tmp_path)) as db:
        body=desk.build(db,tmp_path,frame,slot,AT+timedelta(minutes=1))
        assert len(body["rows"])==25 and body["exits"]["alternatives"]
        assert body["rows"][0]["rank"]==1
        with pytest.raises(ValueError):
            desk.build(db,tmp_path,frame,slot,AT+timedelta(minutes=5))
        for q in frame["chain"]["contracts"]:
            q["quote_timestamp"]=(AT-timedelta(seconds=121)).isoformat()
        assert not desk.build(db,tmp_path,frame,slot,AT)["rows"]


def test_skeptic_can_only_veto(monkeypatch):
    row = dict(rank=1,strategy="long_call",pop=.6,gap=.03,ev=1,risk=100,es=99,size=2,failures=[])
    body = dict(rows=[row],context=dict(hmm=None,breadth=None,expanded=None))
    fake=AsyncMock(side_effect=[dict(rank=1,factor="probability"),dict(veto=1,concern="tail")])
    monkeypatch.setattr(desk.ai,"ask",fake)
    assert asyncio.run(desk.committee(body))["comparison"]==0
    assert "factor" not in fake.call_args_list[1].args[2]
