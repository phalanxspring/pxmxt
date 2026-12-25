import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock
import sqlite3

import pytest
from tests.test_opportunity_api import api_client

from app.analytics import entry_profit as ep
from app.services import entry_study as worker,live_analysis
from app.services.assessments import Evidence


def test_quantity_recovery_and_avoid_double_fees():
    p=ep.evaluate(40,160,9,2,2.60)
    assert p["cost"]==6.6 and p["round_trip"]==13.2
    assert p["gain"]==33.4 and p["risk"]==166.6 and p["ev"]==2.4
    assert p["recovery"]==5 and p["failure_limit"]==pytest.approx(.167)
    assert p==ep.evaluate(40,160,9,2)
    assert ep.evaluate(40,160,9,2,4,1)["ev"]==0


@pytest.mark.parametrize("inputs",[(0,100,0,1),(1,1,1,0),(1,2,3,1),(1,2,float("nan"),1)])
def test_invalid(inputs):
    with pytest.raises(ValueError):
        ep.evaluate(*inputs)


def test_constraints():
    assert ep.assess(ep.evaluate(19,81,8,1),.20,500)["reason"].startswith("Reward")
    assert ep.assess(ep.evaluate(45,55,3,1),.20,500)["reason"].startswith("No positive")
    assert ep.assess(ep.evaluate(33,497,10,1),.01,500)["reason"].startswith("Loss cap")
    assert ep.evaluate(3,97,1,1)["recovery"] is None


def test_weight_dates_and_gate_partial_payoffs():
    t=ep.evaluate(40,60,10,1)
    samples=[(0,5,10,20)]*30+[(1,-20,10,20)]
    h=ep.profile(samples)
    assert h["failure"]==.5 and h["up"]==.25 and h["down"]==.5
    assert ep.assess(t,.2,500,h)["reason"] is None
    samples.extend((d,-10,10,20) for d in range(2,20))
    v=ep.assess(t,.2,500,ep.profile(samples))
    assert v["empirical"]<0 and v["reason"].startswith("Prior outcomes")
    assert ep.bucket("bull_put",.88,.199)!=ep.bucket("bull_put",.88,.20)


def item(n,pnl,rank=1):
    return dict(id=["a",str(n)],terms=ep.evaluate(40,60,10,1),bucket="a",pnl=pnl,rank=rank)


def test_point_in_time_and_duplicate_control():
    sessions={i:[[item(1,-50),item(2,-50,2)],[item(1,-50)]] for i in range(20)}
    stats,profiles=ep.compare(sessions)
    assert profiles["a"]["n"]==40 and stats["qualified"]==0
    sessions[20]=[[item(1,30)]]
    result,_=ep.compare(sessions)
    assert result["qualified"]==1
    assert result["methods"]["history"]["skips"]==1
    assert result["methods"]["expectancy"]["skips"]==0


def test_live_prices_and_qwen_guard(tmp_path,monkeypatch):
    leg=Obj(strategy="bear_call",expiration="2026-12-14",expected_gross_pnl=3.,
            net_probability_of_profit=.85,analysis=Obj(quantity=1,multiplier=100),
            economics=Obj(gross_max_profit=30,gross_max_loss=70,commission_cost=1.30,additional_cost=0.))
    result=Obj(evaluated_at=datetime(2026,12,14,17,tzinfo=timezone.utc),opportunities=[Obj(opportunity=leg)])
    details=[dict(entry_window=dict(floor=.2))]
    worker.attach(tmp_path,details,result,Obj(maximum_loss=500))
    entry=worker.brief(details[0])
    assert entry[1:3]==[-.3,73.3] and entry[4:]==[None,None]
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","test.invalid")
    response=AsyncMock(return_value='{"focus":"maximum_loss","preferred_rank":1,"compare_rank":1,"notes":["PL"],"emphasis":"none"}')
    monkeypatch.setattr(live_analysis,"_completion",response)
    row=Evidence(rank=1,strategy="bear_call",contracts=("PRIVATE1","PRIVATE2"),
                 net_pop=.85,expected_net_pnl=1.70,maximum_loss=71.30)
    review=asyncio.run(live_analysis.analyze([row],(),context=dict(entry_profit=[entry],legs=[[0,1,-2]])))
    assert review["withheld"]=="No positive expectancy after costs"
    prompt=str(response.call_args.args[1]["messages"])
    assert "entry_profit" in prompt and "PRIVATE" not in prompt


def test_missing_close_rebuild_and_no_same_day_history(tmp_path,monkeypatch):
    now=datetime(2026,12,12,1,tzinfo=timezone.utc)
    with sqlite3.connect(tmp_path/"samples.sqlite") as db:
        db.execute("create table samples(attempted,slot,payload)")
        db.execute("insert into samples values('2026-12-11',1,'x')")
    monkeypatch.setattr(worker,"archived",lambda *args:[[item(1,-20)]])
    assert worker.step(tmp_path,now)==900
    assert worker.load(tmp_path)["unresolved"]==1
    with sqlite3.connect(tmp_path/"strike-v1.sqlite") as db:
        db.execute("create table closes(day,price,received)")
        db.execute("insert into closes values('2026-12-11',99,?)",(now.timestamp(),))
    assert worker.step(tmp_path,now)==2
    assert worker.step(tmp_path,now)==900
    assert worker.load(tmp_path,"2026-12-11") is None
    assert worker.load(tmp_path,"2026-12-12")["a"]["failure"]==1
    assert worker.load(tmp_path)["unresolved"]==0




def test_paired_qqq_live_frame(api_client,monkeypatch):
    from app.api.routes import live
    from app.api.auth import get_current_user
    from app.main import app
    from tests.test_discovery_intraday import freeze
    from tests.test_live_discovery import events,ROOT,OPTIONS,AT
    from tests.test_exit_retention import qqq
    client,provider=api_client
    freeze(monkeypatch,AT)
    monkeypatch.setattr(live,"time",Obj(time=lambda:AT.timestamp()))
    monkeypatch.setattr(live,"BATCH",1)
    monkeypatch.setattr(live.ticket_broker,"authorized",lambda owner:True)
    monkeypatch.setitem(app.dependency_overrides,get_current_user,
        lambda:dict(exp=AT.timestamp()+60,iss="test",sub="fixture"))
    provider.get_option_chain.return_value=qqq(AT)
    args=dict(OPTIONS,strategies="bull_put",min_dte=7,max_dte=7)
    headers={"x-ticket-details":"include","x-session-preview":"include","x-discovery-details":"include"}
    first=events(client.get(ROOT+"QQQ",params=args,headers=headers))[0]
    assert first["status"]==200 and "session_preview" not in first
    check=first["details"][0]["entry_window"]["profitability"]
    assert not check["same_day"] and check["cost"]==3.30
    assert check["ev"]==round(first["snapshot"]["opportunities"][0]["opportunity"]["expected_gross_pnl"]-3.3,2)
    monkeypatch.setattr(live.ticket_broker,"authorized",lambda owner:False)
    other=events(client.get(ROOT+"QQQ",params=args,headers=headers))[0]
    assert "profitability" not in other["details"][0]["entry_window"]
