from datetime import date
import numpy as np
import pytest

from review import qqq_paths as paths


def row():
    return dict(entered=301, closed=1700, net=-12, legs=1, risk=20, day="2026-12-29",
                rules={"all":True,"none":False},
                x=dict(legs=[["A",1]],cash=-100,opening_cost=1.65,trigger=1550,target=20,stop=20))


def test_path_uses_only_available_leg_quotes_before_trigger():
    def lookup(slot):
        at = slot*300+1
        if slot==3:
            return at,{}
        if slot==4:
            return at,{"A":(600,1.2,1.3,2)}
        if slot==5:
            return 1550,{"A":(1549,1.2,1.3,2)}
        return at,{"A":(at,1.2,1.3,2)}
    assert paths.path(row(),lookup)==[(2,601,16.7)]


def test_rules_need_distinct_next_slot():
    points=[(2,601,14),(3,901,5),(4,1201,-11),(5,1501,3)]
    assert paths.exit_tests(row(),points)==dict(take_half=5,trail_half=-11,cut_half=3)
    gap=paths.exit_tests(row(),points[:1]+points[2:])
    assert gap["take_half"] is None
    assert paths.exit_tests(row(),points[:1])=={"take_half":None}


def test_missing_marks_never_become_zero_return():
    no=dict(row(),points=[],tests={})
    missing=dict(row(),points=[(2,601,16)],tests={"take_half":None})
    closed=dict(row(),points=[(2,601,16),(3,901,3)],tests={"take_half":3})
    out=paths.exits([no,missing,closed])
    assert out["sampled"]==2 and out["no_mark"]==1
    assert out["observed_green_then_loss"]==2
    assert out["rules"]["take_half"]==dict(triggers=2,comparable=1,missing=1,
                                            recorded=-12,alternative=3,delta=15)
    assert "delta" not in out["rules"]["cut_half"]


def test_risk_and_cost_stress_no_double_counting():
    rows=[row(),dict(row(),entered=600,closed=800),dict(row(),entered=1700,closed=1800)]
    all_rows=paths.policy(rows,"all")
    assert all_rows["peak_risk"]==40
    assert all_rows["net"]==-36 and all_rows["stressed"]==-42
    assert all_rows["stressed_daily_interval"] is None
    assert paths.policy(rows,"none")["net"] is None


def test_prior_prefix_regime_resists_future_mutations():
    bars=np.asarray([[300*i,100,101,99,100,3] for i in range(8)],float)
    history={f"{i:02}":bars.copy() for i in range(21)}
    history["20"][0,2]=110
    history["20"][2,1]=104
    history["20"][4,4]=102
    assert paths.classify(history,"20",5)=="wide reversal"
    history["20"][5:,2]=999
    history["21"]=bars*50
    assert paths.classify(history,"20",5)=="wide reversal"
    assert paths.classify(history,"19",5)=="unknown"
    assert paths.classify(history,"20",2)=="unknown"


def test_after_cutoff_never_opens_archive(tmp_path):
    with pytest.raises(ValueError):
        paths.run(tmp_path,date(2026,12,28),date(2026,12,30))
