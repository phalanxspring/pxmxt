import json
from datetime import date, timedelta
import sqlite3

import pytest

from app.services import index_futures as f, session_risk as risk


def quote(root="/NQ"):
    return dict(assetMainType="FUTURE",symbol=root,realtime=True,
                reference=dict(futureActiveSymbol=root+"H27",futureIsActive=True),
                quote=dict(quoteTime=1000000,bidPrice=99,askPrice=101,bidSize=30,askSize=10,
                           tradeTime=999000,lastSize=7,totalVolume=550))


@pytest.mark.parametrize("field,value", [("realtime",False),("realtime",1),("assetMainType","EQUITY"),
    ("symbol","/ES"),("reference",{}),("reference",dict(futureActiveSymbol="/NQZ26",futureIsActive=False))])
def test_fail_closed(field,value):
    q = quote()
    q[field] = value
    assert "mid" not in f.parse({"/NQ":q},"/NQ",1000)


@pytest.mark.parametrize("now",[999,1016])
def test_quote_time(now):
    assert "mid" not in f.parse({"/NQ":quote()},"/NQ",now)


def test_volume_is_not_order_flow(monkeypatch):
    monkeypatch.setattr(f,"_history",[])
    pair = {r:f.parse({r:quote(r)},r,1000) for r in f.ROOTS}
    for t,vol in [(400,100),(700,250),(1000,550)]:
        f._history.append((t,{r:dict(x,at=t,volume=vol,mid=99 if r=="/NQ" and t<1000 else 100)
                              for r,x in pair.items()}))
    data = f.context(1000)
    assert data["relative_5m_pp"]==1.0101
    row = data["/NQ"]
    assert row["book_imbalance"]==.5 and row["last_size"]==7
    assert row["contracts_per_min_5m"]==60 and row["pace_ratio_5m"]==2
    assert not f.context(999) and not f.context(1016)
    assert "last_size" not in f.context(1015)["/NQ"]


def test_roll_reset_gap():
    current = dict(contract="/NQH27",mid=100,at=200,volume=100)
    for previous in [dict(contract="/NQZ26",at=140),dict(volume=200,at=140),dict(at=100)]:
        assert "contracts_per_min_1m" not in f.metrics(current,[dict(current,**previous)])


def test_private_archive(monkeypatch,tmp_path):
    monkeypatch.setattr(f,"ROOT",tmp_path)
    monkeypatch.setattr(f,"_history",[])
    monkeypatch.setattr(f,"fetch",lambda:{r:dict(quote(r),private="secret") for r in f.ROOTS})
    monkeypatch.setattr(f.time,"time",lambda:1000)
    f.sample()
    path = tmp_path/"index-futures.sqlite"
    assert path.stat().st_mode & 0o077==0
    with sqlite3.connect(path) as db:
        payload = db.execute("select payload from samples").fetchone()[0]
        assert "secret" not in payload and len(json.loads(payload))==2


def test_same_clock_and_touch():
    bars = [[0,102,104,98,102],[1,102,102,101,102]]
    res = risk.compare(102,100,1,[(bars,102,100),(bars,102,102)])
    assert res["sparse"] and res["peers"]==1
    assert res["down_touch"]==1 and res["down_close"]==0 and res["up_touch"]==0


def test_no_future_history(tmp_path):
    path = tmp_path/"historical-qqq-v1.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("create table sessions(symbol,day,bars,close)")
        for d in (date(2026,12,21),date(2026,12,22),date(2026,12,23)):
            s = risk.get_market_session(risk.MarketCalendar.NYSE,d)
            bars = [[s.market_open.timestamp()+i*300,100,101,99,100] for i in range(78)]
            db.execute("insert into sessions values('QQQ',?,?,100)",(str(d),json.dumps(bars)))
    assert risk.describe(s.market_open+timedelta(minutes=30),100,tmp_path)["peers"]==1


def test_forward_audit_preserves_missing_marks():
    prior = dict(index_futures={"/NQ":{"pct_5m":.4,"pace_ratio_5m":2},
                                "/ES":{"pct_5m":.2},"relative_5m_pp":.2},
                 forecasts=[dict(rank=1,strategy="bear_call"),dict(rank=2,strategy="bull_put")])
    marks = [dict(rank=2,midpoint_pnl=None),dict(rank=1,midpoint_pnl=-3)]
    assert not f.audit({},marks)
    data = f.audit(prior,marks)
    assert [x["group"] for x in data]==["aligned","opposed"]
    assert data[0]["midpoint_pnl"] is None and data[1]["midpoint_pnl"]==-3
    assert all(x["nq_accelerating"] for x in data)


def test_active_dated_keys_and_roll():
    assert f.symbols(date(2026,12,25))==["/NQ","/ES","/NQZ26","/NQH27","/ESZ26","/ESH27"]
    active = dict(quote(),symbol="/NQH27",reference={"futureIsActive":True})
    old = dict(quote(),symbol="/NQZ26",reference={"futureIsActive":False})
    raw = {"/NQZ26":old,"/NQH27":active}
    assert f.parse(raw,"/NQ",1000)["contract"]=="/NQH27"
    assert "mid" not in f.parse(raw,"/ES",1000)
    old["reference"]["futureIsActive"]=True
    assert f.parse(raw,"/NQ",1000)["status"]=="ambiguous contract"


def test_dated_symbol_cannot_override_entitlement_or_identity():
    q = dict(quote(),symbol="/NQH27",realtime=False)
    assert "mid" not in f.parse({"/NQH27":q},"/NQ",1000)
    q["realtime"]=True
    assert "mid" not in f.parse({"/NQZ26":q},"/NQ",1000)
    q["reference"]={}
    assert "mid" not in f.parse({"/NQH27":q},"/NQ",1000)
