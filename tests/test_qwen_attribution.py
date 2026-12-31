from datetime import date
import json
import sqlite3
from types import SimpleNamespace

import pytest

from review import shadow_engine as engine, qwen_attribution as q

DAY = date(2026, 12, 31)
SESSION = engine.get_market_session(engine.MarketCalendar.NYSE, DAY)
T = int(SESSION.market_open.timestamp()) + 3000
S = T//300
FRAME = dict(regime="rising / quiet", direction=1, reversal=.2, persistence=.7)
X = dict(id=1, risk=100, target=12, stop=25, cost=3, ev=7)
R = dict(managed_pick=1, style="bull_put", slot=S, underlying="QQQ",
         entered=T+3, x=X, net=-25, buffered=True)


def case(pick=0, state="skip", style="bull_put", x=X):
    info = dict(version=2, options=[x, dict(x, id=2)],
                picks=dict(control=1, primary=pick, challenger=1))
    return S, style, json.dumps(info), json.dumps(dict(control="pending", primary=state, challenger="pending"))


def test_both_sides_of_rejection():
    a = q.compare([(-25, False), (9.5, False), (-2, True), (0, False)])
    assert a["delta"] == 15.5 and a["retained"] == -2
    assert a["saved"] == 25 and a["forgone"] == 9.5
    assert q.compare([])["delta"] is None


@pytest.mark.parametrize("pick,state,key", [(None,"no review","no_review"), (2,"pending","different_choice"),
                                            (0,"busy","unavailable"), (0,"expired","unavailable")])
def test_no_false_veto(pick, state, key):
    cases, _ = q.read_cases([case(pick, state)])
    result = q.rejection(cases, {(S,"bull_put"):R}, {}, {})
    assert result["primary"]["coverage"][key] == 1
    assert result["primary"]["veto"]["delta"] is None
    assert result["challenger"]["veto"]["delta"] == 0


def test_invalid_and_unsettled():
    for row in (case(True), case(3), case(x=dict(X, ev=float("nan"))), case(x=dict(X, target=0))):
        assert q.read_cases([row]) == ({}, {"invalid":1})
    for r in (dict(R, net=None), dict(R, managed_pick=None)):
        cases, _ = q.read_cases([case()])
        assert not q.rejection(cases, {(S,"bull_put"):r}, {}, {})["primary"]["veto"]["matched"]


def test_selection_uses_menu_before_fills():
    cases, _ = q.read_cases([case(), case(style="bear_call", x=dict(X, ev=100)),
                             case(style="bull_call", x=dict(X, ev=9))])
    assert q.rank(cases, {}, {}) == {}
    assert q.rank(cases, {T:FRAME}, {}) == {S:"bull_call"}


def test_exit_and_cost():
    sample = dict(marks=4, results={"adaptive":{1:-12}}, day=str(DAY), net=-25, legs=2)
    key = ("control","bull_put",S,"QQQ",T+3)
    result = q.portfolio("control", [dict(R, buffered=False), dict(R, underlying="NDXP")],
                         {T:FRAME}, {}, {key:sample})
    assert result["exit"]["delta"] == 13
    assert result["filters"]["execution"]["delta"] == 25
    sample["results"]["adaptive"][1] = None
    assert q.portfolio("control",[R],{}, {},{key:sample})["gaps"]["unpriced_exit"] == 1


def test_private_worker_output(tmp_path, monkeypatch):
    db = sqlite3.connect(tmp_path/q.edge.STUDY)
    with db:
        db.execute("create table cases(day,slot,style,memory,states)")
        db.execute("insert into cases values(?,?,?,?,?)", (str(DAY),*case()))
        db.execute("insert into cases values(?,?,?,?,?)", (str(DAY),S+1,*case()[1:]))
    db.close()
    e = SimpleNamespace(root=tmp_path, data={}, cached={}, trials={k:[] for k in engine.ARMS})
    e.trials["control"] = [R]
    e.evaluate = lambda *_: dict(phase="regular", errors={}, portfolios={a:dict(invalid=0) for a in engine.ARMS})
    monkeypatch.setattr(q.regime,"prior",lambda *_: ({},{}))
    monkeypatch.setattr(q.regime,"study",lambda *_: dict(frames={T:FRAME},portfolios=e.evaluate()["portfolios"]))
    e.last_put = e.last_profit = T
    engine.step(e,tmp_path,T+30)
    report = json.loads((tmp_path/f"qwen-attribution-{DAY}.json").read_text())
    assert report["cases"] == 1 and len(report["portfolios"]) == 4
    assert report["reviewers"]["primary"]["veto"]["delta"] == 25
    assert report["reviewers"]["primary"]["joint"]["delta"] == 25
    assert report["strategy"]["delta"] == 0
    assert json.loads((tmp_path/"status.json").read_text())["qwen_attribution"] == T+30


def test_recorded_include_decisions_match_closed_control():
    slot, style, info, states = case()
    cases, gaps = q.read_cases([(slot, style, info, states.replace("pending", "include"))])
    assert not gaps
    result = q.rejection(cases, {(slot, style): R}, {}, {})
    assert result["primary"]["veto"]["delta"] == 25
    assert result["challenger"]["veto"]["matched"] == 1
    assert result["challenger"]["veto"]["delta"] == 0
