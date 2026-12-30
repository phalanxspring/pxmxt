from collections import Counter
from datetime import date, datetime
import json
import sqlite3

import pytest

from review import qqq_seconds as s

DAY=date(2026,12,28)
T=int(datetime(2026,12,28,11,tzinfo=s.edge.ET).timestamp())
A="QQQ   261228C00680000"
B="QQQ   261228C00678000"


def books(t):
    return {A:[t,1,1.05,2,2],B:[t,1.45,1.5,2,2]}


def row():
    return dict(entered=T+1,day=str(DAY),net=-16.6,legs=2,
                x=dict(legs=[[A,1],[B,-1]],cash=40,opening_cost=3.3,
                       trigger=T+15,stop=20,target=10))


def test_marks_and_latency():
    r=s.simulate(row(),lambda t:(t+.2,books(t),{}))
    assert r["marks"]==13
    assert r["results"]["half_stop"][1]==-16.6
    assert r["results"]["confirmed"][5]==-16.6
    assert r["results"]["adaptive"][.25]==-16.6
    assert s.delayed([(302,301,1),(303,302,2)],300,1)==2
    assert s.delayed([(304,303,1)],300,1) is None
    stats=s.summarize([r])["rules"]["adaptive"]
    assert stats["common"]==1 and stats["by_delay"]["1"]["stressed_delta"]==-2


@pytest.mark.parametrize("change,reason",[
    ([T+1,1,1.05,2,2],"stale"),([T+2.3,1,1.05,2,2],"stale"),
    ([T+1.6,1,1.05,2,2],"skew"),([T+2,1,1,2,2],"invalid"),
    ([T+2,1,1.05,2,0],"invalid"),([T+2,1,float("nan"),2,2],"invalid")])
def test_invalid_quotes(change,reason):
    assert s.observe(row(),T+2,(T+2.2,{**books(T+2),A:change},{}))==(reason,None)


def test_gaps_reset_history_and_missing_exits():
    p=[(t,t,-11) for t in (2,4,6,8,10,12,14)]
    assert s.triggers(p,20,10)=={"half_stop":2}
    assert s.triggers([(2,2,-21)],20,10)==dict.fromkeys(s.RULES,2)
    assert s.triggers([(2,2,6),(3,3,2)],20,10)=={"profit_lock":3}
    r=s.simulate(row(),lambda t:(t+.1,books(t),{}) if t==T+14 else None)
    assert r["counts"]["missing_second"]==12
    assert s.summarize([r])["rules"]["half_stop"]["by_delay"]["1"] is None
    assert s.comparison([r])["eligible_fills"]==0


def test_walk_forward_uses_previous_sessions_only():
    rows=[dict(day=f"2026-11-{i:02}",marks=4,counts=Counter(valid=4),legs=2,net=-10,
               results={"adaptive":{1:0}}) for i in range(1,22)]
    assert not s.comparison(rows[:20])["prior_only"]
    rows[-1]["results"]["adaptive"][1]=-30
    assert s.comparison(rows)["prior_only"]==[
        dict(day="2026-11-21",choice="adaptive",stressed_delta=-22)]
    rows[0]["results"]["adaptive"][1]=None
    assert not s.comparison(rows)["prior_only"]


def test_private_sqlite_replay(tmp_path):
    assert s.study(tmp_path,DAY,DAY)["status"]=="no paper archive"
    with pytest.raises(ValueError):
        s.study(tmp_path,DAY,date.max)
    with sqlite3.connect(tmp_path/s.ARCHIVE) as db:
        db.execute("create table seconds(at integer primary key,captured,body,missing)")
        db.executemany("insert into seconds values(?,?,?,?)",
                       [(t,t+.2,json.dumps(books(t)),"{}") for t in range(T+2,T+15)])
    def saved(t):
        return {n:v[:4] for n,v in books(t).items()}
    x=dict(row()["x"],strategy="bear_call",ivs=[.2,.21],spot=670,ev=-3,risk=166.6,pop=.75,
           cost=6.6,entry_delay=1,entry_source="stream",entry_books=saved(T+1),entry_drift=0,
           exit_delay=1,exit_books=saved(T+16),trigger_net=-16.6,exit_drift=0)
    for file,arms in [(s.edge.FILE,["QQQ"]),(s.edge.STUDY,s.edge.ARMS)]:
        with sqlite3.connect(tmp_path/file) as db:
            db.execute("create table signals(day,symbol,style,slot,decided,terms,state)")
            db.execute("create table trials(day,symbol,style,slot,entered,terms,net,closed,reason)")
            for arm in arms:
                args=(str(DAY),arm,"bear_call",T//300)
                db.execute("insert into signals values(?,?,?,?,?,?,'entered')",(*args,T,json.dumps(x)))
                db.execute("insert into trials values(?,?,?,?,?,?,?,?,'protective stop')",
                           (*args,T+1,json.dumps(x),-16.6,T+16))
    from review import paper_close
    with sqlite3.connect(tmp_path/s.edge.FILE) as db:
        ndx=json.dumps(x).replace("QQQ   ","NDXP  ")
        key=(str(DAY),"NDX","bear_call",T//300)
        db.execute("insert into signals values(?,?,?,?,?,?,'entered')",(*key,T,ndx))
        db.execute("insert into trials values(?,?,?,?,?,?,?,?,'protective stop')",
                   (*key,T+1,ndx,-16.6,T+16))
    with sqlite3.connect(tmp_path/s.ARCHIVE) as db:
        for t in range(T+2,T+15):
            both={**books(t),**{k.replace("QQQ   ","NDXP  "):v for k,v in books(t).items()}}
            db.execute("UPDATE seconds SET body=? WHERE at=?",(json.dumps(both),t))
    from review import shadow_engine as shadow
    engine=shadow.Engine(tmp_path)
    session=shadow.get_market_session(shadow.MarketCalendar.NYSE,DAY)
    before={f:f.read_bytes() for f in tmp_path.iterdir()}
    live=engine.evaluate(session,T+30)
    assert set(live["portfolios"])==set(shadow.ARMS)
    for arm,data in live["portfolios"].items():
        n=2 if arm=="operational" else 1
        assert data["invalid"]==0
        assert data["execution"]["recorded"]["accepted"]==n
        assert data["adaptive"]["closed"]["rules"]["adaptive"]["common"]==n
        assert data["allocation"]["fixed_500"]["accepted"]==n
    assert shadow.Engine(tmp_path).evaluate(session,T+30)==live
    result=s.study(tmp_path,DAY,DAY)
    assert result["status"]=="observations available"
    assert len(result["portfolios"])==4
    close=paper_close.report(tmp_path,DAY)
    op=close["portfolios"]["operational"]
    assert op["closed"]==2 and op["recorded_net"]==-33.2
    assert op["symbols"]["NDX"]["execution"]["common_sample"]["entry"]["n"]==1
    assert op["symbols"]["QQQ"]["closed"]==1
    assert len(close["portfolios"])==4
    for p in close["portfolios"].values():
        assert p["rules"]["adaptive"]["by_delay"]["1"]["delta"]==0
    for p in result["portfolios"].values():
        assert p["rules"]["adaptive"]["common"]==1
    assert all(f.read_bytes()==v for f,v in before.items())


def test_noise_can_widen_but_never_past_eighty_percent():
    quiet=[(n,n,0) for n in range(6)]
    noisy=[(n,n,4*(n%2)) for n in range(6)]
    assert s.triggers(quiet+[(6,6,-11)],20,10)["adaptive"]==6
    assert "adaptive" not in s.triggers(noisy+[(6,6,-11)],20,10)
    assert s.triggers(noisy+[(6,6,-16)],20,10)["adaptive"]==6
    assert "adaptive" not in s.triggers(quiet+[(8,8,-11)],20,10)


def test_unmatched_never_part_of_common_sample():
    a=s.simulate(row(),lambda t:(t+.2,books(t),{}))
    b=s.simulate(row(),lambda t:(t+.2,books(t),{}) if t>=T+12 else None)
    result=s.summarize([a,b])["rules"]["half_stop"]
    assert result["triggered"]==2
    assert result["by_delay"]["0.25"]["n"]==2
    assert result["by_delay"]["5"]["n"]==1
    assert result["matched_delays"]["0.25"]["n"]==1
    assert s.observe(row(),T+2,(T+2.2,{},{}))[0]=="absent_leg"
    assert s.observe(row(),T+2,(T+2.2,{}, {A:"stale"}))[0]=="feed_gap"
    assert s.observe(row(),T+2,(T+3,{},{}))[0]=="bad_clock"


def test_close_time_guard():
    from review import paper_close
    from datetime import timedelta
    for day,hour in [(DAY,16),(date(2026,11,27),13)]:
        at=datetime(day.year,day.month,day.day,hour,tzinfo=s.edge.ET)
        with pytest.raises(ValueError):
            paper_close.eligible(day,at+timedelta(seconds=59))
        assert paper_close.eligible(day,at+timedelta(minutes=1))
    with pytest.raises(ValueError):
        paper_close.eligible(date(2026,12,25),at+timedelta(days=100))
