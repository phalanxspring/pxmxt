from datetime import date
import json
from types import SimpleNamespace

import numpy as np
import pytest

from review import managed_edge as m, shadow_engine as s, regime_shadow

DAY = date(2026,12,31)
SESSION = m.get_market_session(m.MarketCalendar.NYSE, DAY)
T = int(SESSION.market_open.timestamp())
STYLE = "bull_put"
X = dict(target=10,stop=25,entry_source="stream",entry_drift=1,exit_drift=2,
         exit_signal="profit target",trigger_net=12,trigger=T+100,exit_delay=1,gain=34)
C = dict(legs=[dict(kind="put",strike=99,units=-100,iv=.2),
               dict(kind="put",strike=98,units=100,iv=.21)],spot=100,minutes=300,cash=12)
R = dict(day=str(DAY),slot=T//300,style=STYLE,underlying="QQQ",entered=T+1,
         closed=T+101,net=10,risk=100,cost=6,legs=2,x=X,contract=C,cost_pass=True)


def history():
    return [dict(m.outcome(R),day=f"2026-12-{28+i%3}",slot=i,
                 cause=m.CAUSES[i%3],elapsed=30+100*i,pnl=.1 if i%3==0 else -.2)
            for i in range(12)]


def test_no_future_and_net_costs():
    h=history()
    v=m.estimate(R,h)
    assert v["ready"] and v["managed"] == -10
    assert v["friction"]["median_per_leg"] == 4.5 and v["friction"]["stressed"] == -10
    assert sum(v["probabilities"].values()) == pytest.approx(1)
    assert v["passage_curve"][60]["still_open"] == pytest.approx(11/12)
    assert v["passage_curve"][1800]["still_open"] == 0
    assert v["bayes"] < 0
    assert v == m.estimate(dict(R,net=500,cost=300),h+[dict(h[0],day=str(DAY),pnl=40)])
    assert not m.estimate(R,h[:9])["ready"]
    assert not m.estimate(R,[dict(p,day="2026-12-29") for p in h])["ready"]
    assert m.outcome(dict(R,net=None)) is None
    assert m.outcome(dict(R,x=dict(X,trigger_net=-1))) is None
    assert m.estimate(R,[dict(v,source="other") for v in h])["friction"] is None


def test_smile_and_stress(tmp_path):
    folder=tmp_path/m.FOLDER
    folder.mkdir()
    raw=dict(at=T,spot_at=T,spot=100,slot=T//300,symbol="QQQ",contracts=[
        dict(name=f"QQQ   261231P{k*1000:08d}",strike=k,right="put",iv=.2,
             bid=.98,ask=1,at=T,size=2) for k in range(97,104)])
    path=folder/f"{T//300}-QQQ.json"
    path.write_text(json.dumps(raw))
    assert m.smile(tmp_path,R) is not None
    assert m.smile(tmp_path,dict(R,entered=T+21)) is None
    assert m.smile(tmp_path,dict(R,entered=T-1)) is None
    raw["contracts"].pop()
    path.write_text(json.dumps(raw))
    assert m.smile(tmp_path,R) is None
    b=np.tile([T-86400,100,101,96,96,500],(78,1))
    assert m.scenario(R,[b]*39,T) is None
    assert m.scenario(R,[b]*40,T)["expected_shortfall"] == -92


def test_correlation_and_cap():
    h=history()
    v=m.dependence(h+[dict(r,style="bear_call") for r in h])
    assert v["bear_call/bull_put"]["rho"] == 1
    other=dict(R,risk=250,closed=R["entered"],style="bear_call")
    assert m.admit(R,[other])[0]
    assert not m.admit(R,[other],v)[0]
    assert not m.admit(R,[dict(other,style=STYLE)])[0]
    assert m.admit(R,[dict(other,closed=T)],v)[0]


def test_pretrigger_checkpoint_and_gaps(tmp_path):
    e=SimpleNamespace(root=tmp_path,cached={})
    def run(rows, prior, now):
        return m.portfolio(e,"control",rows,history(),{},[],T,[],prior,now)
    saved=run([dict(R,net=None,closed=None)],{},T+10)
    assert saved["gaps"]["unsettled"] == 1
    done=run([R],saved["decisions"],T+140)
    assert done["prospective"]["managed"]["delta"] == -10
    assert done["matched"]["managed"]["rejected"] == 1
    assert done["matched"]["joint"]["delta"] is None
    assert done["gaps"]["missing_marks"] == 1
    assert not run([R],{},T+140)["prospective"]["managed"]["n"]
    with pytest.raises(ValueError):
        run([dict(R,entered=T+9)],saved["decisions"],T+140)


def test_stopping_and_validation():
    row=dict(n=4,delta=10,alternative=2)
    arm=dict(rules={STYLE:{"confirmed":row}},prospective=dict.fromkeys(m.MODELS,row),gaps={})
    items=[dict(day=day,portfolios=dict.fromkeys(m.ARMS,arm),invalid={}) for day in m.validation_dates()]
    assert m.stop_choice(items[:2],"control",STYLE) is None
    assert m.stop_choice(items[:3],"control",STYLE)=="confirmed"
    assert m.validate(items)["control"]["managed"]["review"]
    assert not m.validate(items[1:])["control"]["managed"]["review"]
    row["alternative"]=0
    assert not m.validate(items)["control"]["managed"]["review"]


def test_continuous_worker(tmp_path,monkeypatch):
    e=SimpleNamespace(root=tmp_path,data={},cached={},trials={a:[R] for a in m.ARMS})
    e.evaluate=lambda *_:dict(phase="regular",errors={},portfolios={a:dict(invalid=0) for a in m.ARMS})
    monkeypatch.setattr(regime_shadow,"study",lambda *_:dict(frames={},portfolios=e.evaluate()["portfolios"]))
    monkeypatch.setattr(m,"training",lambda *_:({a:history() for a in m.ARMS},{}))
    monkeypatch.setattr(s,"history",lambda *_:[])
    e.last_profit=e.last_put=T+140
    monkeypatch.setattr(s.time,"time",lambda:T+140)
    s.step(e,tmp_path,T+140)
    data=json.loads((tmp_path/f"managed-edge-{DAY}.json").read_text())
    assert not data["promotion"] and set(data["portfolios"])==set(m.ARMS)
    assert json.loads((tmp_path/"status.json").read_text())["managed_edge"]==T+140

def test_warmup_and_fixed_holdout():
    rows = []
    for i, day in enumerate(m.validation_dates()[:84]):
        sample = dict(n=int(i>=4),delta=3,alternative=2)
        arm = dict(gaps={},prospective=dict.fromkeys(m.MODELS,sample))
        rows.append(dict(day=day,portfolios=dict.fromkeys(m.ARMS,arm),invalid={}))
    assert m.validate(rows)["primary"]["stopping"]["review"]
    assert not m.validate(rows[1:])["primary"]["stopping"]["review"]


def test_prior_stop_plan(tmp_path):
    plan=dict(at=T,choices={STYLE:"confirmed"})
    sample=dict(marks=3,results={"confirmed":{1:15}})
    e=SimpleNamespace(root=tmp_path,cached={("control",STYLE,T//300,"QQQ",T+1):sample})
    p=m.portfolio(e,"control",[R],history(),{},[],T,[],{},T+200,plan)
    assert p["prospective"]["stopping"]["delta"] == 5
    plan["at"]=T+2
    p=m.portfolio(e,"control",[R],history(),{},[],T,[],{},T+200,plan)
    assert p["prospective"]["stopping"]["delta"] is None
