from contextlib import closing
from datetime import timedelta
import json
import pytest

from app.analytics import stability as model
from app.services import pop_history as store,decision_desk as desk
from tests.test_decision_desk import AT,sample
from tests.test_qqq_research import freeze,dependencies,Mock,research,make_chain,valid_underlying_observations
from app.services.discovery_context import describe


def test_adaptive_windows_and_shock():
    points = [[i*10,.80+i*.001] for i in range(31)]
    result = model.summarize(points,3600,.1)
    assert result["windows"]["300"]==pytest.approx(.815)
    assert .80<result["stable"]<.83 and result["slope"]==pytest.approx(.6)
    assert model.summarize(points,60,0)["half"]<result["half"]
    drop = model.summarize(points+[[310,.70]],3600,.1)
    assert drop["stable"]==.7 and drop["drop"]
    assert model.summarize(points+[[390,.7]],3600,.1)["stable"] is None


def test_forward_gates():
    assert model.calibrate({i:[(.9,0)] for i in range(29)})["calibrated"] is None
    assert model.calibrate({i:[(.9,0)] for i in range(30)})["calibrated"]<.1
    assert model.calibrate({i:[(.99,1)] for i in range(30)})["calibrated"] is None


def test_persistence_and_scope(tmp_path,monkeypatch):
    monkeypatch.setattr(store,"RESERVE",0)
    (tmp_path/"enabled").touch()
    def add(at,user="x",age=0):
        d = {}
        store.record(tmp_path,at,user,[(d,"long_call",["aaa"],.8,at.timestamp()-age,
                                       str(at.date()),300,.01,[1])])
        return d.get("stability")
    for sec in (0,8,16,16):
        r = add(AT+timedelta(seconds=sec))
    assert len(r["points"])==3 and r["stable"]==pytest.approx(.8)
    assert add(AT,"y")["stable"] is None
    assert add(AT,None)["stable"] is None
    assert add(AT,age=180) is None
    assert add(AT.replace(hour=21)) is None


def test_daily_score_is_idempotent(tmp_path,monkeypatch):
    monkeypatch.setattr(store,"RESERVE",0)
    (tmp_path/"enabled").touch()
    with closing(desk.ledger(tmp_path)) as db:
        body=desk.build(db,tmp_path,sample(),int(AT.timestamp())//300,AT+timedelta(seconds=65))
        r=body["rows"][0]
        assert r["stability"]["gap"]==r["gap"]
        with db:
            db.execute("INSERT INTO studies VALUES(?,?,?,NULL,?)",(1,str(AT.date()),json.dumps(body),90))
        store.settle(tmp_path,db,str(AT.date()))
        store.settle(tmp_path,db,"2026-12-15")
        with closing(store.ledger(tmp_path)) as scores:
            assert scores.execute("SELECT y FROM outcomes").fetchall()==[(1,)]
            assert json.loads(scores.execute("SELECT body FROM rates WHERE bucket!='ready'").fetchone()[0])["days"]==1


def test_live_pipeline(tmp_path,monkeypatch):
    (tmp_path/"enabled").touch()
    monkeypatch.setattr(store,"RESERVE",0)
    provider=Mock()
    freeze(monkeypatch,AT)
    monkeypatch.setattr(dependencies,"create_opportunity_discovery_service",lambda:research.OpportunityDiscoveryService(provider))
    chain=make_chain("QQQ")
    provider.get_option_chain.return_value=chain.model_copy(update={
        "as_of":AT,"underlying_observations":valid_underlying_observations("QQQ",100.,AT),
        "contracts":[q.model_copy(update={"quote_timestamp":AT,"contract":q.contract.model_copy(
            update={"expiration":AT.date()})}) for q in chain.contracts]})
    prepared,result=research.collect()
    details=describe(prepared.chain,result,research.POLICY)
    store.live(details,result,research.POLICY,"owner",tmp_path)
    assert details and all("stability" in d for d in details)
    from app.analytics import entry_window
    entry_window.attach(details,result,research.POLICY,"25")
    assert any(d.get("entry_window",{}).get("floor")==.25 for d in details)
    json.dumps(details,allow_nan=False)


def test_missing_marks_are_unknown(tmp_path):
    import sqlite3
    slot=int(AT.timestamp())//300
    with closing(sqlite3.connect(tmp_path/"samples.sqlite")) as db,db:
        db.execute("CREATE TABLE samples(slot INTEGER,forecasts INTEGER,matched INTEGER,state TEXT)")
        db.executemany("INSERT INTO samples VALUES(?,?,?,?)",[
            (slot,25,0,"saved"),(slot+1,20,18,"saved"),(slot+2,None,None,"unavailable")])
    assert store.coverage(tmp_path,AT.timestamp()+610)==dict(day=str(AT.date()),due=45,matched=18)


def test_holdings_drop_and_gap():
    from app.services import position_watch as w
    from tests.test_position_watch import quote
    name = "QQQ   261214C00100000"
    h = w.holding(dict(instrument=dict(assetType="OPTION",symbol=name, underlyingSymbol="QQQ"),
                       averagePrice=1,shortQuantity=1,longQuantity=0,shortOpenProfitLoss=10))
    def read(seconds,spot,old):
        at = AT+timedelta(seconds=seconds)
        q=quote(name,1,at)
        q["reference"]=dict(nonStandard=False,multiplier=100)
        return w.evaluate(("1234",at.timestamp(),[(h,"QQQ",w.parse_option_symbol(name))],
            {name:q,"QQQ":quote("QQQ",spot,at)},0),old,at)["rows"]
    first=read(0,98,[])
    assert read(15,100.5,first)[0]["metrics"]["pop_drop"]
    assert not read(90,100.5,first)[0]["metrics"]["pop_drop"]


def test_entry_window_credit_decay():
    from app.analytics.entry_window import estimate
    legs = [dict(strike=101,iv=.35,bid_price=.08,ask_price=.1,side=1),
            dict(strike=100,iv=.35,bid_price=.33,ask_price=.35,side=-1)]
    def window(floor,profit=23):
        return estimate(legs,dict(years=7200/31536000,rate=0,dividend=0),100,"call",100,profit,77,7200,floor)
    assert not window(.30)["meets"]
    assert 0<window(.2)["seconds"]<7200
    assert window(.25)["seconds"]<=window(.20)["seconds"]
    assert window(.2,None) is None
    legs[0]["iv"]=None
    assert window(.2)["seconds"] is None
