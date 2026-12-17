import asyncio
import json
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services import live_analysis, pop_history, qqq_guard as guard, shadow
from app.services.assessments import Evidence


def test_adverse_turn_and_speed():
    points = [(600,99),(300,100)]
    g = guard.measure(points,900,101,1,102,dict(drop=True,slope=-9),None)
    assert g["flags"] == ["rapid POP decline","adverse reversal"]
    assert g["speed"] == .4 and g["gap"] == 1
    assert guard.measure(points,900,101,-1,100,None,None)["speed"] == -.4
    put = guard.measure([(600,101),(300,100)],900,99,-1,99,None,None)
    assert put["reversal"] and "strike reached" in put["flags"]
    assert guard.measure(points,1200,101,1,102,None,None)["speed"] is None
    assert guard.measure([],900,101,None,None,None,None)["drop"] is None


def test_prior_sessions_only_and_first_contract_observation(tmp_path):
    with closing(pop_history.ledger(tmp_path)) as db, closing(shadow.ledger(tmp_path)) as f:
        for i in range(21):
            day = f"2026-12-{i+1:02}"
            for rank in (1,2,3):
                db.execute("INSERT INTO outcomes VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (day,100+i,rank,"bear_call:8",.8,int(rank==1),str(min(2,rank)),0,None,None))
            f.execute("INSERT INTO frames VALUES (?,?,?)",
                      (101+i,day,json.dumps(dict(marks={"1":1,"2":2,"3":3}))))
        db.commit()
        f.commit()
    h = guard.history(tmp_path,"2026-12-20",0)["bear_call:8"]
    assert h["n"]==38 and h["rate"] is None
    h = guard.history(tmp_path,"2026-12-21",0)["bear_call:8"]
    assert (h["n"],h["days"],h["failed"],h["rate"]) == (40,20,20,.5)


@pytest.mark.parametrize("support,check,blocked",[
    (0,[1,.1,False,False,None,None],True),
    (1,[1,.1,False,False,None,None],True),
    (2,[1,.1,False,False,None,None],False),
    (3,[1,.1,True,False,None,None],True),
    (3,[1,.1,False,True,None,None],True),
    (3,[0,.1,False,False,None,None],True),
])
def test_live_preference(monkeypatch,support,check,blocked):
    row = Evidence(rank=1,strategy="bear_call",contracts=("A","B"),net_pop=.8,
                   expected_net_pnl=2,maximum_loss=99)
    model = AsyncMock(return_value=json.dumps(dict(support=support,focus="net_pop",
        preferred_rank=1,compare_rank=1,notes=["PE"],emphasis="none")))
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","127.0.0.1")
    monkeypatch.setattr(live_analysis,"_completion",model)
    result = asyncio.run(live_analysis.analyze([row],(),context=dict(
        checks=[check], legs=[[0,1,-2]],headlines=[])))
    assert result["support"]==support and bool(result["withheld"])==blocked
    assert guard.decision([SimpleNamespace(expected_net_pnl=0)],[check],1,3)
    assert guard.decision([row],[],1,3)


def test_debit_short_strike_is_not_a_breach(monkeypatch):
    from datetime import datetime, timezone
    at = datetime(2026,12,16,15,tzinfo=timezone.utc)
    monkeypatch.setattr(guard,"inputs",lambda *args: ([(at.timestamp()-300,99)],{}))
    row = dict(expiry="2026-12-16")
    guard.attach(None,at,102,[(row,"bull_call",.7,[dict(side=-1,strike=101)])])
    assert row["guard"]["gap"] is None
    assert row["guard"]["speed"]<0 and not row["guard"]["flags"]
