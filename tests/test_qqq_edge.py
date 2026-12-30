from datetime import date, datetime, timedelta
import json
import sqlite3

import numpy as np
import pytest

from review import qqq_edge as e, qqq_scenarios as s

DAY=date(2026,12,28)
AT=datetime(2026,12,28,11,tzinfo=e.ET).timestamp()


def terms():
    return dict(cash=40,opening_cost=3,cost=7,risk=166,ev=2,pop=.8,spot=670,
                legs=[["QQQ   261228C00680000",1],["QQQ   261228C00678000",-1]],
                ivs=[.22,.23],entry_delay=1,exit_drift=-2)


def fixture(root):
    with sqlite3.connect(root/e.FILE) as db:
        db.execute("create table trials(day,symbol,style,slot,entered,terms,net,closed,reason)")
        for i,(ticker,net,reason) in enumerate([
            ("QQQ",20,"profit target"),("NDX",100,"profit target"),("QQQ",-50,"protective stop"),
            ("QQQ",None,"unresolved"),("QQQ",12,None),("QQQ",float("inf"),"session close")]):
            db.execute("insert into trials values(?,?,?,?,?,?,?,?,?)",
                (str(DAY),ticker,"bear_call",i,AT,json.dumps(terms()),net,
                 AT+120 if reason else None,reason))


def test_closed_only_no_double_cost_or_portfolio_pooling(tmp_path):
    fixture(tmp_path)
    original=(tmp_path/e.FILE).read_bytes()
    r=e.report(tmp_path,DAY,DAY)
    assert r["portfolios"]["primary"] is None
    arm=r["portfolios"]["QQQ"]
    assert arm["coverage"]==dict(closed=2,open=1,unresolved=1,invalid=1)
    a=arm["overall"]
    assert (a["net"],a["win_rate"],a["profit_factor"],a["closed_drawdown"])==(-30,.5,.4,50)
    assert a["extra_cents_per_leg_each_way"]["1"]==-38
    assert a["entry_delay"]["n"]==2 and a["exit_delay"]["mean"] is None
    assert arm["peak_concurrent_closed_risk"]==332
    assert arm["observed_exits"]["5"]["protective stop"]==.5
    assert arm["validation"]["eligible"]==0 and arm["daily_net_interval"] is None
    assert original==(tmp_path/e.FILE).read_bytes()
    assert len(list(tmp_path.iterdir()))==1


def test_scenario_no_exit_cost_leak(tmp_path):
    fixture(tmp_path)
    rows,_=e.load(tmp_path,e.FILE,("QQQ",),DAY,DAY)
    row=rows["QQQ"][0]
    c=s.contract(row)
    assert c["cash"]==34
    row["x"]["cost"]=1000
    assert s.contract(row)==c
    assert s.stress(c)==s.stress(c)
    for v in s.stress(c).values():
        assert -166.001<=v["mean"]<=34.001
    row["day"]="2026-12-29"
    with pytest.raises(ValueError):
        s.contract(row)
    page=s.preview(tmp_path,DAY,DAY)
    assert "__PAYLOAD__" not in page and "ORDERS DISABLED" in page and "default-src 'none'" in page


@pytest.mark.parametrize("func",[e.report,s.preview])
def test_upcoming_dates_blocked(tmp_path,func):
    today=datetime.now(e.ET).date()
    with pytest.raises(ValueError):
        func(tmp_path,DAY,today)


def test_walk_forward_and_sparse_samples():
    rows=[dict(day=str(DAY-timedelta(days=50-i)),style="bear_call",risk=100+i,
               cost=3+i%3,net=12 if i%3 else -10,ev=i%7,legs=2,x={"opening_cost":(3+i%3)/2}) for i in range(40)]
    assert e.forecast(rows[:19],rows[20]) is None
    f=e.forecast(rows,rows[25])
    assert f["training_count"]==25 and f["q25_return"] is not None
    rows[25]["net"]=-100000
    for row in rows:
        row["cost"] = row["x"]["cost"] = 500
    assert e.forecast(rows,rows[25])==f
    assert 0<=f["boosted"]<=1
    assert e.walk(rows)["eligible"]==20
    assert e.interval([5]*20)==[5,5]


def test_regime_chronology():
    rng=np.random.default_rng(42)
    days=[dict(day=str(DAY-timedelta(days=150-i)),spot=600+float(rng.normal()),rv=.0001)
          for i in range(120)]
    a=s.regimes(days)
    assert sum(a["hmm"].values())==pytest.approx(1)
    assert a["volatility"]["garch"]>0
    assert np.isfinite(a["kalman_log_return"])
    with pytest.raises(ValueError):
        s.regimes(days[::-1])
    assert s.regimes([]) is None
