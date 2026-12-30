import copy
from datetime import date
import json
import pytest
from review import qqq_gates as g


def example():
    x = dict(legs=[["A",1],["B",-1]],strategy="test",entry_source="stream",
             entry_books={"A":[301,1,1.04,2],"B":[301,1.2,1.24,2]},
             entry_drift=1,exit_drift=2,opening_cost=3.3,stop=20,target=30,cash=16)
    return (dict(day="2026-12-29",slot=1,style="test",legs=2,entered=302,x=x,
                 net=-5,ev=-1),dict(strategy="test",legs=copy.deepcopy(x["legs"]),cash=17,cost=6.6,ev=2))


def test_fixed_opening_evidence():
    r,s=example()
    flags,cost=g.gates(r,300,s)
    assert cost==14.6 and flags["combined"] and flags["signal_ev_positive"]
    assert not flags["opening_ev_positive"]
    r.update(net=300,cost=999)
    r["x"].update(exit_drift=200,exit_books={})
    assert g.gates(r,300,s)==(flags,cost)
    r["x"]["stop"]=18.6
    assert not g.gates(r,300,s)[0]["stressed_inside_stop"]


@pytest.mark.parametrize("quote", [[300.25,1,1.04,2],[301,1,1.04,0],[301,2,1,2],
                                   [301.5,1,1.04,2],[303,1,1.04,2],[301,1,float("nan"),2]])
def test_invalid_books(quote):
    r,s=example()
    r["x"]["entry_books"]["A"]=quote
    with pytest.raises(ValueError):
        g.gates(r,300,s)


def test_unlinked_signals_are_not_invented_fills():
    r,s=example()
    e=g.audit([r],{(r["day"],"test",1):("failed recheck",300,json.dumps(s)),
                   (r["day"],"test",2):("entered",600,json.dumps(s))})
    assert e["issues"]=={"unlinked_close":1,"entered_without_valid_close":1}
    assert e["rules"]=={}


def test_cost_stress_and_omissions():
    r,_=example()
    r.update(flags={"all":True,"no":False},friction=14.6)
    result=g.compare([r,dict(r,net=7)])
    assert result["all"]["net"]==2 and result["all"]["stressed_net"]==-6
    assert result["all"]["break_even_extra_cents"]==.25
    assert result["no"]["net"] is None
    assert result["no"]["missed"]==7 and result["no"]["avoided"]==5


def test_cutoff(tmp_path):
    with pytest.raises(ValueError):
        g.run(tmp_path,date(2026,12,29),date(2026,12,30))
