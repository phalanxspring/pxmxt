from datetime import date
import numpy as np
import pytest
from review import qqq_audit as a


def test_price_reconciliation():
    x = dict(legs=[["A",1]], entry_books={"A":[301,1,1.1,5]},
             exit_books={"A":[320,1.2,1.3,5]}, opening_cost=1.65, cash=-110)
    r = dict(x=x, slot=1, entered=302, closed=321, cost=3.3, net=6.7)
    assert a.waterfall(r) == pytest.approx(dict(midpoint=20,crossing=10,impact=2,fees=1.3,net=6.7))
    with pytest.raises(ValueError):
        a.waterfall(dict(r, net=7))
    for bad in ([322,1.2,1.3,5],[320,1.2,1.3,0],[320,1.2,1.3,float("nan")]):
        x["exit_books"]["A"] = bad
        with pytest.raises(ValueError):
            a.waterfall(r)


def test_paired_skip_and_abstention():
    states = dict(primary="closed",control="closed",challenger="skip")
    events = [dict(states=states,net=dict(primary=5,control=v)) for v in (10,-20,None)]
    events.append(dict(states=dict(states,primary="busy"),net=dict(control=-100)))
    got = a.paired(events,"challenger")
    assert got == dict(matched=2,excluded=2,delta=10,avoided_loss=20,forgone_profit=10)


def test_session_prefix_only():
    day = "2026-12-29"
    s = a.get_market_session(a.MarketCalendar.NYSE,date.fromisoformat(day))
    bars = [[s.market_open.timestamp()+i*300,100,102,99,101,50] for i in range(78)]
    b = a.grid(day,bars)
    with pytest.raises(ValueError):
        a.grid(day,bars[:-1])
    h = {str(i).zfill(2):b.copy() for i in range(25)}
    h[day] = b
    slot = int(b[3,0]/300)
    before = a.analogs(h,day,slot)
    b[3:,4] = 99
    np.testing.assert_array_equal(before,a.analogs(h,day,slot))
    with pytest.raises(ValueError):
        a.analogs(h,day,slot-1)


def test_recovery_stops_at_reentry(monkeypatch):
    monkeypatch.setattr(a,"close_time",lambda day:5000)
    row = dict(day="D",style="S",entered=301,closed=350,
               x=dict(legs=[["A",1]],cash=-100,opening_cost=1.65))
    book = lambda slot: {"A":[slot*300+1,1.1,1.2,5]}
    assert a.replay(row,[row],book) == 6.7
    assert a.replay(row,[row,dict(row,entered=700)],book) is None
    assert a.replay(row,[row],lambda slot:{}) is None
