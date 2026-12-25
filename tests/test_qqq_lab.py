import asyncio
from datetime import date, datetime, timezone
import json
import sqlite3
from unittest.mock import AsyncMock

import pytest

from app.analytics import qqq_lab as lab
from app.services import ai_research, decision_desk, qqq_history as h, qqq_lab as worker


def test_stress():
    leg = dict(kind="call",units=-100,strike=101,iv=.2,t=.001,oi=50,
               symbol="a",greeks=dict(gamma=.1))
    row = dict(legs=[leg,dict(leg,units=100,strike=102,symbol="b")],
               cash=30,commission=0,ev=8,half=2,risk=70,failures=[],rank=1)
    peers = [dict(ret=r,high=.05) for r in (0,.05)]
    x = lab.stress(row,100,peers,dict(variance=.001,outside=False))
    assert x["es"] == pytest.approx(73.30)
    assert x["mean"] == pytest.approx(-23.30)
    assert x["touch"] == 1 and x["recovery"] == .5
    assert x["status"] == "Wait" and x["variance_gap"] < 0
    assert lab.positioning([row,row],100)["unsigned"] == 100000


def test_no_future_input():
    bars = [[i,100,101,99,100,1] for i in range(78)]
    a = lab.observation("a",bars,99,100,12)
    bars[-1] = [77,100,100,90,90,1]
    b = lab.observation("b",bars,99,90,12)
    assert a["move"] == b["move"] and b["flip"] == 1
    with pytest.raises(ValueError):
        lab.predict([a]*39,0)
    f,_ = lab.predict([a]*40,.5)
    assert f["outside"] and f["nonlinear"]<=1
    assert lab.validate([a]*70) is None
    assert lab.validate([a]*70+[b])["coverage"] == 0


def test_worker(tmp_path, monkeypatch):
    end = date(2026,12,23)
    monkeypatch.setattr(h,"target",lambda now:end)
    now = datetime.now(timezone.utc)
    with h.ledger(tmp_path) as db:
        for day,s in sorted(h.days(end).items())[-95:]:
            bars = [[s.market_open.timestamp()+300*i,100,101,99,100,1] for i in range(78)]
            db.execute("INSERT INTO sessions VALUES(?,?,?,?,?)",("QQQ",str(day),json.dumps(bars),100,1))
    assert worker.step(tmp_path,now)==900
    report = worker.report(tmp_path)
    assert len(report["clocks"])==4 and report["pending"]==1
    at = datetime.fromisoformat("2026-12-28T15:30:05+00:00")
    assert worker.attach(tmp_path,at,100,[dict(expiry="2026-12-28")],{}) is None
    at = datetime.fromisoformat("2026-12-23T15:30:05+00:00")
    assert worker.attach(tmp_path,at,100,[dict(expiry=str(end))],{}) is None
    answer = dict(calibration="bins",skeptic="baseline")
    ask = AsyncMock(side_effect=[TimeoutError(),answer])
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","local")
    monkeypatch.setattr(ai_research,"ask",ask)
    with pytest.raises(TimeoutError):
        asyncio.run(worker.review(tmp_path))
    assert worker.report(tmp_path)["pending"]==1
    asyncio.run(worker.review(tmp_path))
    worker.step(tmp_path,now)
    assert worker.report(tmp_path)["review"]==answer and ask.await_count==2
    assert ask.call_args.args[2]==report["clocks"]


def test_prospective(tmp_path):
    records = [dict(day="prior",move=.001,variance=.0001,ret=.002,high=.003,low=-.002,
                    jump=.001,flip=0,reversal=0)]*80
    with sqlite3.connect(tmp_path/worker.FILE) as db:
        db.execute("CREATE TABLE runs(day,profiles,metrics)")
        db.execute("INSERT INTO runs VALUES(?,?,?)",("2026-12-22",
            h.encode(dict(close=100,samples={"10:30":records})),
            h.encode({"10:30":lab.validate(records)})))
    at = datetime.fromisoformat("2026-12-23T15:30:05+00:00")
    row = dict(expiry="2026-12-23",cash=-20,commission=0,rank=1,ev=1,half=2,
               risk=20,failures=["test"],size=1,strategy="long_call",pop=.5,gap=0,es=20,
               legs=[dict(kind="call",units=100,strike=100,iv=.1,t=.001,oi=5,
                          symbol="x",greeks={"gamma":.1})])
    context = dict(hmm=None,breadth=None,expanded=None,index_futures=dict(relative_5m_pp=.1))
    panel = worker.snapshot(tmp_path,at,100,[row],context)
    assert panel["relative"]==.1 and panel["cases"][0]["touch"] is None
    context["lab"]=panel
    payload = decision_desk.committee_inputs(dict(rows=[row],context=context))
    assert payload["lab"]["watch"][0][0]==1 and payload["rows"][0]["failures"]==1
    assert "legs" not in h.encode(payload)
    assert worker.snapshot(tmp_path,at.replace(minute=32),100,[row],context) is None


def test_settled_comparison():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE studies(slot,body,close)")
    assert worker.outcomes(db)["original"] is None
    for i,close in enumerate([100,102,None]):
        case = dict(rank=2,flags=["wait"] if i==0 else [])
        row = dict(rank=2,failures=[],cash=-50,commission=0,
                   legs=[dict(units=100,kind="call",strike=100)])
        body = dict(day=str(i),at=str(i),rows=[row],context=dict(lab=dict(cases=[case])))
        db.execute("INSERT INTO studies VALUES(?,?,?)",(6*i,h.encode(body),close))
    result = worker.outcomes(db)
    assert result["count"]==2 and result["skips"]==1
    assert result["original"]==pytest.approx(48.35)
    assert result["guarded"]==pytest.approx(74.175)
