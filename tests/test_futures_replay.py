import asyncio
from datetime import date,datetime,timedelta,timezone
from contextlib import closing
from types import SimpleNamespace

import pytest
from app.analytics import futures_replay as calc
from app.services import futures_history as worker, ai_research


def row(rank=1,strategy="bear_call",ev=3):
    return dict(rank=rank,strategy=strategy,net_pop=.8,maximum_loss=100,expected_net_pnl=ev)


def series():
    return {t:(100+t/300,100+t) for t in range(0,1500,300)}


def test_no_future_return_or_volume():
    bars = series()
    at = datetime.fromtimestamp(950,timezone.utc)
    features = calc.evidence([bars,bars],at)
    assert features["relative"]==0
    assert features["nq"]["contracts_per_min"]==200
    bars[1200] = (1,99)
    assert features==calc.evidence([bars,bars],at)
    del bars[300]
    assert calc.evidence([bars,bars],at) is None


def test_alignment_and_abstention():
    r = [row(),row(2,"bull_put")]
    f = dict(nq=calc.signal(series(),900),es=calc.signal(series(),900))
    assert calc.select(r,f,1)==dict(baseline=1,momentum=2,activity=2,qwen=1,combined=0)
    assert calc.select(r,f,2)["combined"]==2
    assert calc.select(r,f,0)["qwen"]==0
    f["es"]["move"]=-1
    assert calc.select(r,f,2)["momentum"]==1
    with pytest.raises(ValueError):
        calc.select(r,f,3)


def test_matched_pnl_and_drawdown():
    result=calc.summary([(1,2,{"1":-2,"2":7}),(1,1,{"1":-5}),(1,0,{"1":-3}),(1,2,{"1":1,"2":None})])
    assert result["avoided"]==2 and result["missing"]==1 and result["trades"]==2
    assert result["delta"]==12 and result["factor"]==1.4 and result["drawdown"]==5
    assert calc.summary([])["net"] is None


def test_no_unbounded_risk():
    assert calc.candidates([row(1,"short_call"),dict(row(2),maximum_loss=501),row(3)])==[row(3)]
    with pytest.raises(ValueError):
        calc.candidates([row(),row()])


def test_pair_requires_distinct_products_same_expiry_prior_volume(tmp_path):
    t=datetime(2026,12,14,14,30,tzinfo=timezone.utc)
    session=SimpleNamespace(session_date=t.date(),market_open=t,market_close=t+timedelta(hours=6))
    prior=SimpleNamespace(market_open=t-timedelta(days=3),market_close=t-timedelta(days=3,hours=-6))
    with closing(worker.ledger(tmp_path)) as db:
        for name,price in [("/ESZ26",6000),("/NQH27",21000),("/NQZ26",20000)]:
            worker.save(db,"FRD",name,t,t,[(prior.market_open.timestamp()+300,price,11000),
                        (t.timestamp()+300,price,100)],"loaded")
            matched=worker.pair_for(db,session,prior)
            if name!="/NQZ26":
                assert not matched
        assert matched[:2]==("FRD","Z26")
        assert [list(x.values())[0][0] for x in matched[2]]==[20000,6000]


def test_jobs_bounded_duplicate_safe(tmp_path):
    dates=[date(2026,12,24)-timedelta(days=i) for i in range(200)]
    calls=[]
    def fetch(name,start,end):
        assert 0<=(end-start).days<28
        calls.append(name)
        return []
    with closing(worker.ledger(tmp_path)) as db:
        while worker.download(db,dates,fetch):
            pass
        assert sorted(calls)==sorted(["/NQZ26","/ESZ26","/NQH27","/ESH27"])
        assert not worker.download(db,dates,fetch)


def test_sample_hash(tmp_path):
    p=tmp_path/"ES.zip"
    p.write_bytes(b"wrong")
    with pytest.raises(ValueError):
        list(worker.free_rows(p,"ES",date.today(),date.today()))


def test_blind_review_retry_and_summary(tmp_path,monkeypatch):
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","test.invalid")
    monkeypatch.setattr(worker.history,"target",lambda now:now.date())
    inputs=dict(rows=[row()],futures=dict(nq=calc.signal(series(),900),es=calc.signal(series(),900)))
    with closing(worker.ledger(tmp_path)) as db,db:
        db.execute("INSERT INTO trials VALUES(1,'2026-12-14',?,?,NULL,NULL)",
                   (worker.encode(inputs),worker.encode({"1":-9})))
    async def offline(*args):
        raise TimeoutError
    monkeypatch.setattr(ai_research,"ask",offline)
    with pytest.raises(TimeoutError):
        asyncio.run(worker.review(tmp_path))
    assert worker.report(tmp_path)["pending"]==1
    async def answer(stage,prompt,data,schema):
        assert stage=="history_review" and data==inputs and "results" not in data
        return dict(rank=0,reason="risk")
    monkeypatch.setattr(ai_research,"ask",answer)
    asyncio.run(worker.review(tmp_path))
    report=worker.report(tmp_path)
    assert not report["pending"] and report["arms"]["qwen"]["delta"]==9
    assert report["arms"]["baseline"]["net"]==-9
