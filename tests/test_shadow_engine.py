from datetime import date,datetime
import json
import sqlite3

import numpy as np
import pytest

from review import shadow_engine as s


DAY=date(2026,12,28)
SESSION=s.get_market_session(s.MarketCalendar.NYSE,DAY)
OPEN=int(SESSION.market_open.timestamp())


def test_volatility_point_in_time():
    history=[np.array([[i,100,102,98,100+i*.01,1] for i in range(78)]) for _ in range(60)]
    points={OPEN+i*300:100+i*.1 for i in range(7)}
    p=s.predict(points,history,OPEN,78)
    first=p["forecasts"][0]
    assert first["realized_bp"] is None
    points.update({OPEN+i*300:130. for i in range(7,13)})
    later=s.predict(points,history,OPEN,78)["forecasts"][0]
    assert first["vol_bp"]==later["vol_bp"] and later["realized_bp"]>0
    missing = s.predict({t:v for t,v in points.items() if t != OPEN},history,OPEN,78)
    assert missing["status"] == "missing opening midpoint"
    assert missing["forecasts"] == [] and missing["scored"] == 0
    assert s.predict({},history,OPEN,78)["status"] == "waiting for seven consecutive quotes"
    del points[OPEN+300]
    assert not any(v["slot"]==OPEN+1800 for v in s.predict(points,history,OPEN,78)["forecasts"])
    assert not s.predict(points,history,OPEN,42)["forecasts"]


def test_market_read_is_fresh_and_bounded(tmp_path):
    with sqlite3.connect(tmp_path/s.MARKET) as db:
        db.execute("create table quotes(day,phase,slot,batch,state,received,body)")
        for i in range(4):
            slot=OPEN+300*i
            q=dict(fresh=i!=1,realtime=i!=2,bid=100,ask=102,at=slot+5)
            db.execute("insert into quotes values(?,'Regular',?,0,'received',?,?)",
                       (str(DAY),slot,slot+20,json.dumps({"QQQ":q})))
    assert s.midpoints(tmp_path,DAY,OPEN+900)=={OPEN:101}


def test_budget_does_not_spend_future_profit():
    def r(at,net):
        return dict(day=str(DAY),entered=at,closed=at+60,risk=300,net=net,legs=2,underlying="QQQ",
                    contract=dict(spot=100,legs=[],cash=0))
    a,b,c=r(OPEN,-250),r(OPEN+30,400),r(OPEN+70,50)
    assert s.allocate([a,b,c],500,True)["accepted"]==1
    assert s.allocate([a,b,c],500,False)["accepted"]==2
    assert s.allocate([r(OPEN,500),b],500,True)["accepted"]==1
    assert s.outcome([dict(a,closed=None,net=None)])["net"] is None


def test_closed_loop_without_source_writes(tmp_path,monkeypatch):
    monkeypatch.setattr(s,"RESERVE",0)
    source=tmp_path/"input"
    source.mkdir()
    engine=s.Engine(source)
    assert s.step(engine,tmp_path,OPEN+65)==15
    status=json.loads((tmp_path/"status.json").read_text())
    assert status["errors"]["seconds"]=="missing archive"
    assert not list(source.iterdir())
    assert s.step(engine,tmp_path,OPEN-180)==60
    assert json.loads((tmp_path/"status.json").read_text())["phase"]=="premarket"
    s.step(engine,tmp_path,datetime(2026,12,25,11,tzinfo=s.edge.ET).timestamp())
    assert json.loads((tmp_path/"status.json").read_text())["phase"]=="non-session"


def test_disk_reserve(tmp_path,monkeypatch):
    monkeypatch.setattr(s,"RESERVE",10**20)
    with pytest.raises(OSError):
        s.save(tmp_path,"test.json",{})
    assert not list(tmp_path.iterdir())
