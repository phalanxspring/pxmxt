from contextlib import closing
from datetime import timedelta
import gzip
import json
import sqlite3

import numpy as np
from app.analytics import management as m
from app.services import execution_watch as watch, position_watch as w
from tests.test_decision_desk import sample, AT
from tests.test_position_watch import quote


def test_delayed_capture():
    pnl = np.array([[0.,10.,-5.,0.],[0.,10.,11.,11.]])
    r = m.summarize(pnl,np.zeros_like(pnl),10.,100.,5)
    assert r["selected"]["capture"]==.5 and r["surrender"]==.5
    assert r["selected"]["ev"]==3 and r["delays"][0]["capture"]==1
    assert m.STYLES["Low maintenance"]==120


def test_narrowing():
    name = "QQQ   261214P00100000"
    h = w.holding(dict(instrument=dict(assetType="OPTION",symbol=name, underlyingSymbol="QQQ"),
                       averagePrice=2,shortQuantity=1,longQuantity=0,shortOpenProfitLoss=10))
    def read(seconds,value,old):
        at = AT+timedelta(seconds=seconds)
        return w.evaluate(("1234",at.timestamp(),[(h,"QQQ",w.parse_option_symbol(name))],
            {name:quote(name,value,at),"QQQ":quote("QQQ",101,at)},0),old,at)["rows"]
    first = read(0,1.80,[])
    second = read(15,1.90,first)[0]
    assert second["metrics"]["narrowing"] and second["exit_window"]["seconds"]==15
    assert not read(60,1.90,first)[0]["metrics"]["narrowing"]


def test_schedule(tmp_path,monkeypatch):
    monkeypatch.setattr(watch,"RESERVE",0)
    raw = json.dumps(sample()).replace('"C105"','"QQQ   261214C00105000"').replace('"C100"','"QQQ   261214C00100000"')
    with closing(sqlite3.connect(tmp_path/"samples.sqlite")) as db,db:
        db.execute("CREATE TABLE samples(slot INTEGER,payload BLOB)")
        db.execute("INSERT INTO samples VALUES(?,?)",(int(AT.timestamp())//300,gzip.compress(raw.encode())))
    calls = []
    def batch(names):
        calls.append(names)
        return {n:quote(n,1.,AT) for n in names}
    watch.tick(tmp_path,AT,batch,lambda:AT)
    assert not calls
    (tmp_path/"enabled").touch()
    for sec in (-7200,0,1,14,16):
        now = AT+timedelta(seconds=sec)
        watch.tick(tmp_path,now,batch,lambda:now)
    assert list(map(len,calls))==[2,2]
    assert watch.report(tmp_path,AT.timestamp()+3600)["latest"]==AT.timestamp()
    assert watch.report(tmp_path,AT.timestamp()+3600)["matched"]==0


def test_replay_gap():
    case = dict(start=0,end=300,legs=[["a",1]],cost=100,fee=1,target=10,stop=-50)
    rows = [[i,{"a":[1.2,1.3,i]}] for i in range(15,136,15)]
    assert watch.replay(case,rows)==1
    assert watch.replay(case,rows[:2]+rows[3:]) is None
    rows[-1][1]["a"][0]=1.11
    assert watch.replay(case,rows)==0
