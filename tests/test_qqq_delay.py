import pytest
from datetime import date
from review import qqq_delay as d

LEGS = [["A",1],["B",-1]]


def books(t):
    return {"A":[t,1,1.1,2,2],"B":[t,1.5,1.6,2,2]}


def test_cash_direction_and_cost():
    assert d.mark(LEGS,books,300,304,True)==("matched",36.7)
    assert d.mark(LEGS,books,300,304,False)==("matched",-63.3)


@pytest.mark.parametrize("bad",[[300,1,1.1,2,2],[301.3,1,1.1,2,2],
                               [301,1,1.1,0,2],[301,1,1,2,2],[301,1,2,2,float("nan")]])
def test_no_stale_skewed_or_empty_books(bad):
    data=books(301)
    data["A"]=bad
    assert d.mark(LEGS,lambda t:data,300,302,True)==("invalid_or_unsynchronized",None)


def test_missingness_no_carry_forward():
    assert d.mark(LEGS,lambda t:None,300,304,True)==("no_sample",None)
    assert d.mark(LEGS,lambda t:{},300,304,True)==("no_contract",None)
    def one(t):
        k="A" if t%2 else "B"
        return {k:books(t)[k]}
    assert d.mark(LEGS,one,300,304,True)==("partial",None)
    assert d.mark(LEGS,books,300,301.9,True)==("no_sample",None)


def test_replay_pairs_and_reentry(monkeypatch):
    monkeypatch.setattr(d,"close_time",lambda day:5000)
    monkeypatch.setattr(d,"receipt",lambda *args:dict(entry=36.7,exit=-63.3))
    x=dict(legs=LEGS,trigger=330,entry_delay=1,exit_delay=2,entry_drift=3,
           exit_drift=4,entry_source="stream",exit_source="stream")
    r=dict(entered=301,closed=332,day="D",style="S",slot=1,x=x,net=-26.6)
    signals={("D","S",1):(300,"{}")}
    got=d.replay([r],signals,books)
    assert got["common_sample"]["entry"]==dict(n=1,net_change={"1":0,"3":0,"5":0})
    assert got["timing"]["exit"]["signed_adverse_dollars"]==4
    later=dict(r,entered=334,slot=2)
    limited=d.replay([r,later],signals,books)
    assert limited["invalid"]==1
    assert "exit" not in limited["common_sample"]
    assert limited["coverage"]["exit +1s"]["window_cut_short"]==1


def test_cutoff(tmp_path):
    with pytest.raises(ValueError):
        d.run(tmp_path,date(2026,12,29),date(2026,12,30),books=True)
