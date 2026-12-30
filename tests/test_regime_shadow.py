import json
from datetime import date
from types import SimpleNamespace

import numpy as np
import pytest

from review import regime_shadow as r, shadow_engine as s

DAY = date(2026,12,31)
SESSION=s.get_market_session(s.MarketCalendar.NYSE,DAY)
T=int(SESSION.market_open.timestamp())
F=dict(regime="falling / quiet", direction=-1, persistence=.65, reversal=.3,volatility_bp=10)


def test_rolling_no_future_and_opening_gap():
    points={T+i*300: 100-i*.1 for i in range(1,9)}
    bars=[np.array([[T-(n+1)*86400+i*300,100-i*.01] for i in range(78)]) for n in range(60)]
    t=T+2400
    assert r.forecast(points,T,t-300,bars) is None
    f=r.forecast(points,T,t,bars)
    assert f["regime"].startswith("falling") and f["history"]==60
    points[t]=1000
    points[t+600]=2000
    bars.append(np.array([[T+i*300,1] for i in range(78)]))
    assert r.forecast(points,T,t,bars)==f
    assert r.scored(points,{t:f})["n"]==1
    assert r.forecast(points,T,t,bars[:39]) is None
    del points[t-900]
    assert r.forecast(points,T,t,bars) is None


def test_asymmetry_and_history():
    assert r.asymmetry([])["net"] is None
    assert r.asymmetry([10,10,-50])["loss_in_wins"]==5
    x=dict(stop=20,target=10,ev=5)
    assert r.evaluate("bear_call",x,F,{},"primary")["selection"]
    assert not r.evaluate("bull_call",x,F,{},"primary")["selection"]
    prior={("primary","bear_call",F["regime"]):dict(days=3,**r.asymmetry([-50,10]*5))}
    assert not r.evaluate("bear_call",x,F,prior,"primary")["suspension"]
    assert r.evaluate("bear_call",x,F,prior,"control")["suspension"]
    prior[next(iter(prior))]["days"]=2
    assert r.evaluate("bear_call",x,F,prior,"primary")["suspension"]
    assert not r.evaluate("bear_call",dict(x,stop=40),F,{},"control")["asymmetry"]
    assert not r.evaluate("bear_call",x,dict(F,reversal=.7),{},"control")["selection"]


def test_buffer_and_no_made_up_fill():
    a=dict(spot=100,legs=[["buy",1],["sell",-1]],strike_offsets=[1,.01],cash=25,ev=20,risk=50)
    b=dict(a,strike_offsets=[2,1],ev=10)
    assert r.strike_menu({"bear_call":[a,b]},F,30)["bear_call"]==b
    assert r.strike_menu({"bear_call":[a]},F,30)=={}
    assert r.compare([])["net"] is None
    assert r.compare([(dict(net=-10,legs=2),False)])["delta"]==10


def test_portfolio_clock_and_exclusions():
    def row(t):
        return dict(underlying="QQQ",entered=T+t,closed=T+t+120,style="bear_call",
            slot=T//300,risk=300,legs=2,net=20,x=dict(stop=20,target=10,ev=10))
    rows=[row(0),row(60),row(121),dict(row(200),net=None,closed=None),
          dict(row(250),underlying="NDXP")]
    out=r.portfolio("primary",rows,{T:F},{},{},{})
    assert out["filters"]["allocation"]["kept"]==2
    assert out["filters"]["allocation"]["baseline"]==60
    assert out["filters"]["strike"]["matched"]==0
    assert out["missing"]==dict(stop_archive=3,strike_menu=3,unsettled=1)
    assert r.stop_rule("bull_put",rows[0]["x"])=="adaptive"
    assert r.stop_rule("bear_put",rows[0]["x"])=="profit_lock"


def test_worker_output_isolated(tmp_path,monkeypatch):
    monkeypatch.setattr(s,"RESERVE",0)
    engine=SimpleNamespace(root=tmp_path,data={T:1},trials={})
    engine.evaluate=lambda *_:dict(phase="regular",portfolios={},errors={})
    calls=[]
    def study(*_):
        calls.append(1)
        return dict(portfolios=dict.fromkeys(s.ARMS))
    monkeypatch.setattr(r,"study",study)
    for t in (T,T+15,T+60):
        s.step(engine,tmp_path,t)
    assert len(calls)==2 and (tmp_path/f"regime-{DAY}.json").exists()
    monkeypatch.setattr(r,"study",lambda *_: {} )
    s.step(engine,tmp_path,T+120)
    assert "regime_study" in json.loads((tmp_path/"status.json").read_text())["errors"]
    assert json.loads((tmp_path/f"{DAY}.json").read_text())["errors"]=={}


def test_native_json_negative_pricing_model_ev():
    flags=r.evaluate("bear_call",dict(stop=10,target=10,ev=np.float64(-2)),F,{},"primary")
    assert json.loads(json.dumps(flags,allow_nan=False))["selection"] is False
