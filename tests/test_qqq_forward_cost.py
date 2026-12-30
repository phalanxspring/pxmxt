from datetime import date, datetime, timezone
import json
import sqlite3

import numpy as np
import pytest

from review import qqq_regime_check as m, qqq_forward_cost as f


def test_state_uses_completed_bars_only():
    bars = np.array([[i,100+i,102+i,99+i,101+i,1] for i in range(18)],float)
    before = m.slots(bars)
    bars[6:,4] = 80
    after = m.slots(bars)
    assert before[6][:2] == after[6][:2]
    assert before[6][2] == 0 and after[6][2] == 1
    assert after[13][3] is None
    labels,scores = m.evaluate([before]*60,after)
    assert labels[6] == "rising / quiet"
    assert m.summarize([scores])["reversal_brier"]["slots"] >= 1
    assert m.evaluate([before]*39,after)==({},[])


def test_insufficient_peers():
    prior = [{6:("range",.01,1,22.)}]*60
    states, scores = m.evaluate(prior,{6:("falling",.02,1,10.)})
    assert states[6]=="falling / elevated" and not scores
    assert m.summarize([scores])["volatility_mae_bp"] is None


def test_case_matching():
    obs = dict(row={"x":{"legs":[["q",1]]}},net=-1200,sides=2)
    verified = {arm:{(1,"a"):obs} for arm in ("primary","control")}
    states = dict(primary="include",control="include",challenger="skip")
    cases = [(1,"a",json.dumps(states)),(2,"b",json.dumps(states)),
             (3,"c",json.dumps(dict(states,primary="busy")))]
    report = f.aligned(cases,verified,{})
    assert report["excluded"]=={"busy":1,"unverified":1}
    matched = report["groups"]["all"]
    assert matched["matched"]==1
    assert matched["arms"]["challenger"]["delta"]==12
    assert matched["arms"]["challenger"]["stress_delta"]==14
    verified["control"][1,"a"] = dict(obs,row={"x":{"legs":[["r",1]]}})
    assert f.aligned(cases,verified,{})["excluded"]["identity"]==1


def test_calibration_and_availability():
    obs = dict(sides=4, row=dict(x=dict(entry_drift=2,exit_drift=-4,
        entry_delay=.6,exit_delay=4,entry_source="stream")))
    stats = f.calibrate([obs]*4,None)
    assert stats["entry"]["all"]["quote_change"] is None
    data = dict(portfolios=dict(QQQ=dict(complete=True,execution=stats)))
    assert f.prior_cost([data]*4,"QQQ") is None
    pred = f.prior_cost([data]*5,"QQQ")
    assert pred==dict(entry=1,exit=0)
    cost = f.calibrate([obs],None,pred)["entry"]["stream fast"]["calibration"]
    assert cost["pinball"]==0 and cost["zero"]==.75
    data["portfolios"]["QQQ"]["complete"] = False
    assert f.prior_cost([data]*6,"QQQ") is None


def test_calibration_never_double_charges():
    rows = [dict(slot=1,buffer=300,net=1050,sides=4),dict(slot=2,buffer=100,net=-500,sides=4)]
    data = f.policies(rows,{1:"range / quiet"},dict(entry=1,exit=0))
    assert data["unclassified"]==1
    assert data["calibrated"]["stress"]["0"]["net"]==10.5
    assert data["quiet"]["available"]==1
    assert f.policies(rows,{},None)["calibrated"] is None


def test_capture_must_precede_fill():
    with sqlite3.connect(":memory:") as db:
        db.execute("create table seconds(at,captured,body,missing)")
        db.execute("insert into seconds values(10,10.7,?,?)",(json.dumps({"a":[10.5,1,1.01,2,2]}),"{}"))
        obs = dict(decided=10,row=dict(entered=10.6,x=dict(legs=[["a",1]],cash=-101,opening_cost=1.65)))
        assert f.capture_delta(db,obs,True) is None
        obs["row"]["entered"] = 10.8
        assert f.capture_delta(db,obs,True)==0


def test_no_revisions_or_future_training(tmp_path,monkeypatch):
    now = datetime(2027,1,6,22,tzinfo=timezone.utc)
    for day in ("2026-12-29","2026-12-30","2026-12-31","2027-01-04","2027-01-06"):
        (tmp_path/f"{day}.json").write_text(json.dumps(dict(day=day,version=1,
            forward=True,created=now.timestamp() if day=="2027-01-04" else 1)))
    monkeypatch.setattr(f,"report",lambda *args:dict(portfolios={"QQQ":{}}))
    assert f.run(tmp_path,tmp_path,date(2027,1,5),now)["earlier_reports"]==2
    with pytest.raises(FileExistsError):
        f.run(tmp_path,tmp_path,date(2027,1,5),now)
    with pytest.raises(ValueError):
        f.run(tmp_path,tmp_path,date(2027,1,7),now)


def test_receipts(tmp_path,monkeypatch):
    from test_paper_lab import seed, scan_evidence
    from test_session_paper import DAY
    monkeypatch.setattr(scan_evidence,"RESERVE",0)
    seed(tmp_path)
    groups,_,counts = f.sample(tmp_path,f.edge.FILE,("QQQ",),DAY)
    assert len(groups["QQQ"])==counts["QQQ"]["closed"]==1
    with pytest.raises(ValueError):
        m.study(tmp_path,m.START,True)
