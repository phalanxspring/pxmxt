import asyncio
from contextlib import closing
from datetime import timedelta
import json
from unittest.mock import AsyncMock

import pytest

from app.analytics.managed_learning import disagreement
from app.services import managed_policy as policy, managed_study as study, session_paper as paper
from app.market_calendar import get_market_session, MarketCalendar
from review.managed_agreement import audit

DAY = policy.START
SESSION = get_market_session(MarketCalendar.NYSE, DAY)
T = SESSION.market_open.timestamp()+80
SLOT = int(T)//300
K = "bear_call"


def row(i, ev):
    return dict(strategy=K, spot=600, ev=ev, risk=i*100, gain=55, pop=.7,
                target=15, stop=25, cost=6.6, ivs=[.2, .22], oldest=T,
                legs=[[str(i), 1], ["short", -1]])


def clock(monkeypatch):
    for module in (paper, policy):
        monkeypatch.setattr(module, "time", type("Clock", (), {"time": lambda: T}))


def test_menu():
    assert [r["ev"] for r in policy.shortlist({K: [row(i,i) for i in range(1,5)]})[K]] == [4,3,2]


@pytest.mark.parametrize("ev,decision", [(-2, 0), (0, 0), (1, 1)])
def test_control_no_model(monkeypatch, ev, decision):
    clock(monkeypatch)
    ask = AsyncMock(side_effect=ValueError)
    monkeypatch.setattr(policy.ai, "ask", ask)
    picks = asyncio.run(policy.decide({K:[row(1,ev)]}, {}, {"at":T-16}, "unknown", "flat", {}, T+1))
    assert picks == dict(primary={}, control={K:decision}, challenger={})
    assert ask.await_count == 1


def test_separate_strikes_and_history(tmp_path, monkeypatch):
    clock(monkeypatch)
    (tmp_path/"enabled").touch()
    ask = AsyncMock(side_effect=[{K:2}, {K:0}])
    monkeypatch.setattr(policy.ai, "ask", ask)
    pool = {K:[row(1,5), row(2,4)]}
    ctx = dict(at=T, futures_bp={"/NQ":1}, imbalance=.3)
    asyncio.run(policy.run(tmp_path,SESSION,SLOT,pool,ctx,{}))
    first, second = ask.await_args_list
    assert "qqq_analogues" not in first.args[2]
    assert second.args[2]["qqq_analogues"] == ctx
    assert second.args[2]["movement"] == "unknown"
    assert len(first.args[2]["strategies"][K]) == 2
    assert not (tmp_path/paper.FILE).exists()
    with closing(paper.ledger(tmp_path,paper.STUDY)) as db, db:
        stored = {arm: json.loads(terms)["risk"] for arm,terms in db.execute("SELECT symbol,terms FROM signals")}
        assert stored == {"primary":200, "control":100}
        db.execute("""INSERT INTO trials(day,symbol,style,slot,entered,terms,net,closed,reason)
            SELECT day,symbol,style,slot,decided,terms,CASE symbol WHEN 'primary' THEN 10 ELSE -5 END,
            decided+5,'profit target' FROM signals""")
        keys = {r[0]:json.loads(r[-1]) for r in study.outcomes(db,DAY+timedelta(days=1))}
        assert keys["primary"][-1] == 2 and keys["control"][-1] == 1
    result = study.report(tmp_path,DAY,DAY)["groups"]["all"]
    assert result["agreement"]["delta"] == dict(primary=15,control=0,challenger=5)
    assert result["arms"][2]["missed"] == 0
    assert audit(tmp_path,DAY)["signal_mismatches"] == 0
    assert audit(tmp_path,DAY)["ranked_splits"] == 1


def test_exclusions():
    events = [dict(picks=dict(primary=1,control=0,challenger=i),net={"primary":10},
                   states=dict(primary="closed",control="skip",challenger=s))
              for i,s in ((1,"busy"),(None,"no review"),(2,"failed recheck"),(1,"open"))]
    d = disagreement(events,study.ARMS)
    assert (d["ranked"],d["reviewed"],d["split"],d["settled"]) == (4,3,3,0)


def test_real_scan_without_flow(tmp_path,monkeypatch):
    from app.services import flow_context
    clock(monkeypatch)
    (tmp_path/"enabled").touch()
    monkeypatch.setattr(flow_context,"evidence",lambda *_: None)
    quotes=[paper.Contract("QQQ   261231C00601000",601,"call",1.3,1.32,.1,T,10),
            paper.Contract("QQQ   261231C00602000",602,"call",1,1.02,.1,T,10)]
    monkeypatch.setattr(paper,"snapshot",lambda *_:(600,T,quotes))
    ask=AsyncMock(side_effect=[{K:"skip"},{K:1}])
    monkeypatch.setattr(policy.ai,"ask",ask)
    asyncio.run(paper.scan(tmp_path,"QQQ",SESSION,SLOT))
    assert ask.await_count == 2
    with closing(paper.read(tmp_path/paper.FILE)) as db:
        assert not db.execute("SELECT 1 FROM signals").fetchone()
    with closing(paper.read(tmp_path/paper.STUDY)) as db:
        states=json.loads(db.execute("SELECT states FROM cases").fetchone()[0])
        assert states["primary"]=="include" and states["challenger"]=="no review"


def test_stale_expiry_and_pause(tmp_path, monkeypatch):
    clock(monkeypatch)
    (tmp_path/"enabled").touch()
    ask=AsyncMock()
    monkeypatch.setattr(policy.ai,"ask",ask)
    pool={K:[dict(row(1,2),oldest=T-17)]}
    asyncio.run(policy.run(tmp_path,SESSION,SLOT,pool,None,{}))
    assert not ask.await_count
    with closing(paper.read(tmp_path/paper.STUDY)) as db:
        assert not db.execute("SELECT 1 FROM signals").fetchone()
        assert json.loads(db.execute("SELECT states FROM cases").fetchone()[0])["control"]=="expired"
    (tmp_path/"pause-auto-paper").touch()
    asyncio.run(policy.run(tmp_path,SESSION,SLOT,{K:[row(1,2)]},None,{}))
    assert not ask.await_count


def test_control_recheck(tmp_path, monkeypatch):
    clock(monkeypatch)
    (tmp_path/"enabled").touch()
    monkeypatch.setattr(policy.ai,"ask",AsyncMock(return_value={K:0}))
    with closing(paper.ledger(tmp_path)):
        pass
    asyncio.run(policy.run(tmp_path,SESSION,SLOT,{K:[row(1,5)]},None,{}))
    monkeypatch.setattr(paper,"books_for",lambda *_:{"example":True})
    monkeypatch.setattr(paper,"cross",lambda *_:10)
    monkeypatch.setattr(paper,"reprice",lambda *_:dict(row(1,-1),cash=10))
    paper.event(tmp_path,{},T+1,"stream")
    with closing(paper.read(tmp_path/paper.STUDY)) as db:
        assert db.execute("SELECT state FROM signals").fetchall()==[("failed recheck",)]
        assert not db.execute("SELECT 1 FROM trials").fetchone()
