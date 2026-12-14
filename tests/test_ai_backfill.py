import asyncio
from contextlib import closing
from datetime import timedelta
import sqlite3
from unittest.mock import AsyncMock

import pytest

from app.database.repositories.research import record
from app.services import ai_backfill as bf, ai_research as ai
from app.services.qqq_research import encode
from tests.test_ai_research import AT, payload


def archive(root):
    slot = int(AT.timestamp())//300
    with closing(sqlite3.connect(root/"samples.sqlite")) as db, db:
        db.execute("CREATE TABLE samples(slot INTEGER PRIMARY KEY,payload BLOB)")
        for i in range(3):
            data = payload(AT+timedelta(minutes=i*5))
            data["marks"] = [{"rank":1,"midpoint_pnl":98765}]
            db.execute("INSERT INTO samples VALUES(?,?)",(slot+i,encode(data)))
    return slot


def test_replay_isolation(tmp_path,monkeypatch):
    monkeypatch.setattr(bf,"owner",lambda:None)
    slot = archive(tmp_path)
    now = AT.timestamp()+600
    ai.write(tmp_path,dict(kind="review",key=f"review-{slot}",slot=slot),
             dict(pick=0,rows=[]),AT.timestamp()+1)
    bf.index(tmp_path,now)
    bf.index(tmp_path,now)
    assert bf.status(tmp_path)["pending"]==2
    scope,key,job=bf.next_job(tmp_path,now)
    assert key==f"regime-{slot}"
    assert job["memory"]["total"]==0 and job["trend"]==[105]
    bf.finish(tmp_path,scope,key,dict(model="test",regime="uncertain"),now)
    scope,key,job=bf.next_job(tmp_path,now)
    assert key==f"review-{slot+1}" and job["memory"]["total"]==1
    assert "PRIVATE" not in str(job) and "98765" not in str(job)
    assert (tmp_path/"backfill.sqlite").stat().st_mode & 0o777==0o600


def test_reconnect(tmp_path,monkeypatch):
    monkeypatch.setattr(bf,"owner",lambda:None)
    (tmp_path/"enabled").touch()
    monkeypatch.setattr(ai,"RESERVE",0)
    monkeypatch.setattr(ai,"plan",lambda *_:None)
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","192.168.0.1")
    news=AsyncMock(side_effect=AssertionError("No modern headlines"))
    monkeypatch.setattr(ai.discovery_news,"headlines",news)
    fake=AsyncMock(side_effect=[TimeoutError(), '{"strength":["exposure","uncertain"],"rank":1}',
        '{"concern":["payoff","loss"],"veto":1}','{"rank":2,"focus":"losses"}'])
    monkeypatch.setattr(ai.live_analysis,"_completion",fake)
    with closing(bf.connect(tmp_path)) as db,db:
        bf.enqueue(db,"qqq","review-1",AT.timestamp(),dict(kind="review",symbol="QQQ",
            at=AT.timestamp(),rows=ai.features(payload()),retrospective=True))
    with pytest.raises(TimeoutError):
        asyncio.run(ai.Research(tmp_path).step())
    assert bf.status(tmp_path)["retrying"]==1
    assert not bf.next_job(tmp_path,ai.time.time())
    with closing(bf.connect(tmp_path)) as db,db:
        db.execute("UPDATE jobs SET due=0")
    worker=ai.Research(tmp_path)
    asyncio.run(worker.step())
    asyncio.run(worker.step())
    view=worker.dashboard()
    assert view["performance"]["total"]==0 and not view["reviews"]
    assert view["backfill"]["pending"]==0 and view["backfill"]["completed"]==1
    assert view["backfill"]["recent"][0]["pick"]==2 and fake.await_count==4
    news.assert_not_awaited()


def test_discovery_scope(tmp_path,db_session,monkeypatch):
    who="a"*64
    monkeypatch.setattr(bf,"owner",lambda:who)
    row=dict(rank=1,strategy="long_call",contracts=["PRIVATE"],net_pop=.7,
             maximum_loss=100,expected_net_pnl=2,mark=98765)
    for i,source in enumerate(["qwen","fallback",None,"fallback"]):
        data=dict(rows=[row],stale=True,pick=None)
        if source:
            data["review_source"]=source
        record(db_session,who if i!=3 else "b"*64,"discovery_sample","QQQ",
               AT+timedelta(minutes=i),data)
    now=AT.timestamp()+600
    with closing(bf.connect(tmp_path)) as db,db:
        bf.index_discovery(db,who,db_session,now)
        bf.index_discovery(db,who,db_session,now)
    assert bf.status(tmp_path)["pending"]==2
    scope,key,job=bf.next_job(tmp_path,now)
    assert not job["legacy"] and "PRIVATE" not in str(job) and "98765" not in str(job)
    fake=AsyncMock(return_value=dict(rank=1,focus="exposure",strength=["exposure"],concern=["loss"]))
    monkeypatch.setattr(ai,"ask",fake)
    result=asyncio.run(bf.evaluate(job))
    bf.finish(tmp_path,scope,key,result,now)
    assert bf.next_job(tmp_path,now)[2]["legacy"]
    assert bf.status(tmp_path)["recent"][0]["stale"]
    monkeypatch.setattr(bf,"owner",lambda:"b"*64)
    assert not bf.next_job(tmp_path,now) and not bf.status(tmp_path)["recent"]


def test_damaged_archive_does_not_block_later_reviews(tmp_path,monkeypatch):
    monkeypatch.setattr(bf,"owner",lambda:None)
    slot=archive(tmp_path)
    with closing(sqlite3.connect(tmp_path/"samples.sqlite")) as db,db:
        db.execute("UPDATE samples SET payload=? WHERE slot=?",(b"bad gzip",slot))
    now=AT.timestamp()+600
    bf.index(tmp_path,now)
    assert bf.status(tmp_path)["skipped"]==2
    assert bf.next_job(tmp_path,now)[1]==f"review-{slot+1}"
