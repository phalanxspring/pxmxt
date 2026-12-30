import pytest
import json
from types import SimpleNamespace
from review import profit_shadow as s
from review.shadow_engine import ARMS


def row(t, end, net):
    return dict(entered=t,closed=end,net=net,risk=200)


def test_stop():
    p=s.replay([row(1,3,500),row(2,5,-80),row(3,4,20),row(4,6,-100)],{})
    assert p["fixed_500"]["net"]==44000
    assert p["fixed_500"]["delta"]==10000
    assert p["fixed_500"]["avoided"]==1
    assert p["baseline"]["giveback"]==18000


def test_trail():
    p=s.replay([row(1,2,400),row(3,4,-60),row(5,6,100)],{})
    assert p["trailing"]["stop"]==4
    assert p["trailing"]["delta"]==-10000
    assert p["first_risk"]["stop"]==2


def test_unresolved():
    p=s.replay([row(1,2,100),row(3,None,None)],{})
    assert p["fixed_100"]["delta"] is None
    assert p["baseline"]["pending_exit"]==1
    assert p["regime"]["missing_frames"]==1
    with pytest.raises(ValueError):
        s.replay([row(2,1,2)],{})


def test_simultaneous():
    p=s.replay([row(1,4,550),row(2,4,-100)],{})
    assert p["fixed_500"]["stop"] is None
    assert s.cents(1.005)==101


def test_regime():
    f=dict(regime="range / elevated",reversal=.1)
    p=s.replay([row(1,305,250)],{300:f})
    assert p["regime"]["stop"]==305
    assert s.threshold(dict(f,reversal=.5))==10000
    assert s.threshold(dict(f,regime="range / quiet"))==35000


def test_history():
    rows=[row(1,2,101),row(3,4,-50)]
    history=[s.replay(rows,{})]*20
    assert s.replay(rows,{},history[:-1])["continuation"]["stop"] is None
    assert s.replay(rows,{},history)["continuation"]["stop"]==2
    groups={a:rows for a in ARMS}
    prior=[s.study(d,5,True,groups,{},[]) for d in ("2026-12-30","2026-12-31","2027-01-04")]
    output=s.study("2027-01-04",5,True,groups,{},prior+prior)
    for arm in ARMS:
        assert output["portfolios"][arm]["fixed_100"]["prior_changed_days"]==1


def test_update(tmp_path):
    session=SimpleNamespace(session_date="2026-12-31")
    engine=SimpleNamespace(trials={a:[] for a in ARMS})
    report=dict(phase="regular",portfolios={a:dict(invalid=0) for a in ARMS})
    s.update(engine,tmp_path,session,4,report)
    path=tmp_path/"profit-2026-12-31.json"
    assert not json.loads(path.read_text())["closed"]
    report["portfolios"]["operational"]["invalid"]=1
    with pytest.raises(ValueError):
        s.update(engine,tmp_path,session,5,report)
