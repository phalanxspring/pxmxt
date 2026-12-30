import asyncio
from contextlib import closing
import json
import sqlite3
from unittest.mock import AsyncMock

import pytest

from app.services import paper_archive as a, paper_stream as stream, session_paper as p
from review import qqq_delay

T = 1797432060
NAMES = tuple(f"QQQ   261216C0060{i}000" for i in range(8))


def quote(name):
    return dict(key=name, delayed=False, QUOTE_TIME_MILLIS=T*1000,
                BID_PRICE=1, ASK_PRICE=1.1, BID_SIZE=1, ASK_SIZE=2)


def test_four_portfolios_share_stream(tmp_path,monkeypatch):
    monkeypatch.setattr(stream,"time",type("Clock",(),{"time":lambda:T+.1}))
    for i,arm in enumerate(("QQQ","primary","control","challenger")):
        with closing(p.ledger(tmp_path,p.FILE if not i else p.STUDY)) as db,db:
            terms=json.dumps(dict(legs=[[NAMES[i*2],1],[NAMES[i*2+1],-1]]))
            args=("2026-12-16",arm,"style",T//300,T,terms)
            if i%2:
                db.execute("INSERT INTO signals VALUES(?,?,?,?,?,?,'pending')",args)
            else:
                db.execute("INSERT INTO trials(day,symbol,style,slot,entered,terms) VALUES(?,?,?,?,?,?)",args)
    f=stream.Feed(tmp_path)
    sock=AsyncMock()
    assert asyncio.run(f.sync(sock,T))=="subscribed"
    f.receive({"content":[quote(n) for n in NAMES]})
    row=a.sample(f,T+.5)
    assert set(json.loads(row[2]))==set(NAMES)
    assert json.loads(row[3])=={}
    assert f.queue.qsize()==1
    sock.level_one_option_subs.assert_awaited_once_with(list(NAMES))
    monkeypatch.setattr(a,"RESERVE",0)
    assert a.write(tmp_path,[row,row],T)
    with closing(sqlite3.connect(tmp_path/a.FILE)) as db:
        assert db.execute("SELECT * FROM seconds").fetchall()==[row]
        assert qqq_delay.mark([(NAMES[0],1),(NAMES[1],-1)],lambda t:json.loads(row[2]),
                              T-1,T+1,True)[0]=="matched"
        a.write(tmp_path,[],T+a.RETENTION+1)
        assert not db.execute("SELECT * FROM seconds").fetchall()


def test_missing_and_rejected(tmp_path):
    f=stream.Feed(tmp_path)
    f.names=NAMES
    f.cache={n:quote(n) for n in NAMES}
    for i,change in enumerate([dict(delayed=True),dict(BID_PRICE=float("nan")),
            dict(ASK_SIZE=0),dict(QUOTE_TIME_MILLIS=(T-1)*1000),dict(BID_PRICE=2)]):
        f.cache[NAMES[i]].update(change)
    del f.cache[NAMES[5]]
    row=a.sample(f,T+.5)
    assert len(json.loads(row[3]))==6
    assert len(json.loads(row[2]))==2
    assert json.loads(a.sample(f,T+1)[2])=={}
    f.retry=T+30
    assert json.loads(a.sample(f,T+.5)[2])=={}
    f.names=()
    assert json.loads(a.sample(f,T+.5)[2])=={}
    f.names=NAMES*5
    with pytest.raises(ValueError):
        a.sample(f,T)


def test_disk_and_failure_isolation(tmp_path,monkeypatch):
    monkeypatch.setattr(a,"RESERVE",10**20)
    assert not a.write(tmp_path,[],T)
    assert not (tmp_path/a.FILE).exists()
    def broken(*args):
        raise OSError
    monkeypatch.setattr(a,"write",broken)
    batch=[(T,T,"{}","{}")]
    asyncio.run(a.drain(tmp_path,batch))
    assert not batch


def test_final_flush(tmp_path,monkeypatch):
    rows=[]
    monkeypatch.setattr(a,"write",lambda root,batch,now:rows.extend(batch) or True)
    async def exercise():
        task=asyncio.create_task(a.record(tmp_path,stream.Feed(tmp_path),lambda *_:True))
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.gather(task,return_exceptions=True)
    asyncio.run(exercise())
    assert len(rows)==1


def test_isolated_source(tmp_path,monkeypatch):
    day=qqq_delay.date(2026,12,16)
    monkeypatch.setattr(a,"RESERVE",0)
    f=stream.Feed(tmp_path)
    f.names=NAMES[:2]
    f.cache={n:quote(n) for n in f.names}
    a.write(tmp_path,[a.sample(f,T+.1)],T)
    monkeypatch.setattr(qqq_delay,"portfolio_reports",lambda root,start,end,lookup:lookup(T))
    assert set(qqq_delay.run(tmp_path,day,day,paper_books=True))==set(f.names)
    with pytest.raises(ValueError):
        qqq_delay.run(tmp_path,day,day,paper_books=True,books=True)
    with pytest.raises(ValueError):
        qqq_delay.run(tmp_path,day,qqq_delay.date.max,paper_books=True)
