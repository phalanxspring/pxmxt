import asyncio
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace

import pytest
from test_hosted import public
from app.analytics.research_studies import backtest, stress
from app.services import operations as ops, market_context as market, position_watch as watch
from app.services.model_scheduler import Scheduler
from app.main import app
from app.api.auth import get_current_user


def test_queue():
    async def run():
        q = Scheduler()
        async def job():
            async with q.reserve("committee"):
                raise AssertionError()
        async with q.reserve("hypothesis"):
            pending = asyncio.create_task(job())
            await asyncio.sleep(0)
            async with q.reserve("assistant"):
                assert q.status()["waiting"]==1
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending
        assert not q.pending and not q.active.total()
    asyncio.run(run())


def test_validation():
    first = dict(rank=1,probability=.5,dte=8,spread=.2,loss=500,expectancy=-5,size=3)
    trials = [dict(day=str(n+100),rows=[first,dict(first,rank=2,probability=.9)],marks={"1":0,"2":1})
              for n in range(50)]
    assert backtest(trials)["reviewable"]
    assert not backtest(trials,2)["reviewable"]
    for row in trials[40:]:
        row["marks"]["2"]=-2
    study = backtest(trials)
    assert study["candidate"]=="high_probability" and not study["reviewable"]
    daily = [dict(complete=True,through_close=True,held=10,test=[20,22,19,10]) for _ in range(10)]
    assert ops.benchmark(dict(daily=daily))["reviewable"]
    daily[0]["complete"]=False
    assert not ops.benchmark(dict(daily=daily))["reviewable"]


def test_stress():
    now = datetime(2026,12,14,16,tzinfo=timezone.utc)
    row = dict(asset="EQUITY",symbol="QQQ",quantity=2,signal="hold",until=now.timestamp()+30,
               underlying=dict(mark=500),contract=dict(mark=500),pnl=-5)
    data = dict(state="open",rows=[row])
    assert stress(data,now,-.05,.05)["net"]==-50
    data["rows"].append(dict(row,asset="OPTION",root="QQQ",symbol="QQQ   261218C00500000",
                             multiplier=100,contract=dict(mark=5)))
    assert stress(data,now,.05,.05)["net"]>50
    assert stress(data,now+timedelta(minutes=1),0,0)["net"] is None


def test_context(tmp_path,monkeypatch):
    now = datetime(2026,12,14,16,0,35,tzinfo=timezone.utc)
    raw = b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART;TZID=US-Eastern:20261215T083000\nSUMMARY:Costs\n"
    event = market.parse("Calendar",raw,now)[0]
    assert datetime.fromtimestamp(event["at"],timezone.utc).hour==13
    calls = []
    monkeypatch.setattr(market,"market_quotes",lambda: calls.append(True) or {})
    for dt in [now,now,now+timedelta(hours=10)]:
        ops.collect_peers(tmp_path,dt)
    assert len(calls)==1
    records = [(i,dict(QQQ=[10+i,i*300],SPY=[20+i*2,i*300])) for i in range(13)]
    assert market.correlations(records)[0]["correlation"]==1
    assert market.correlations(records[1:])[0]["correlation"] is None
    ops.save(tmp_path,"feeds",{"Calendar":dict(items=[event])})
    monkeypatch.delenv("DASHBOARD_QWEN_HOST",raising=False)
    assert asyncio.run(ops.consult(tmp_path,"Costs"))["sources"]
    assert (tmp_path/"operations.sqlite").stat().st_mode & 0o777==0o600
    async def fake(*args):
        return dict(issue="sample",assessment="defer")
    monkeypatch.setattr(ops.ai,"ask",fake)
    asyncio.run(ops.nightly(tmp_path,"day"))
    assert ops.results(tmp_path,0)["lab"]["data"]["decision"]=="defer"


def test_trades(monkeypatch):
    broker = watch.broker
    client = SimpleNamespace(get_transactions=object(),Transactions=SimpleNamespace(
        TransactionType=SimpleNamespace(TRADE="TRADE")))
    monkeypatch.setattr(watch,"client_for",lambda _:client)
    monkeypatch.setattr(broker,"mapped_accounts",lambda *_:{"a":("123","x"),"b":("456","y")})
    monkeypatch.setattr(broker,"binding",lambda _,x:x+"!")
    record = dict(accountNumber="456",activityId=1,time=datetime.now(timezone.utc).isoformat(),
                  type="TRADE",status="VALID",netAmount=15)
    def fake(c,method,key,**args):
        assert method is client.get_transactions and key=="y"
        assert args["transaction_types"]==["TRADE"] and args["end_date"]-args["start_date"]==timedelta(days=30)
        return [record]
    monkeypatch.setattr(broker,"fetch",fake)
    result = ops.trades("owner","y!!")
    assert result["realized"] is None and result["rows"][0]["cash"]==15
    end = datetime(2025,12,31,tzinfo=timezone.utc)
    def archive(*args,**kwargs):
        assert kwargs["end_date"]==end and kwargs["start_date"]==end-timedelta(days=30)
        return [dict(record,activityId=i,time=(end-timedelta(hours=i)).isoformat(),
                     status="PENDING" if i==1 else "VALID") for i in range(104)]
    monkeypatch.setattr(broker,"fetch",archive)
    page = ops.trades("owner","y!!",fills=True,before=int(end.timestamp()))
    assert len(page["rows"])==102 and page["execution_allowed"] is False
    assert set(page["rows"][0])=={"at","symbols","cash","realized","status"}
    monkeypatch.setattr(broker,"fetch",fake)
    record["accountNumber"]="123"
    with pytest.raises(ValueError):
        ops.trades("owner","y!!")


def test_gate(public,monkeypatch,tmp_path):
    path = "/dashboard/operations"
    assert public.get(path).status_code==401
    monkeypatch.setitem(app.dependency_overrides,get_current_user,lambda:{"iss":"test","sub":"owner"})
    monkeypatch.setattr(watch.broker,"authorized",lambda _:False)
    assert public.get(path).status_code==403
    monkeypatch.setattr(watch.broker,"authorized",lambda _:True)
    monkeypatch.setattr(ops.operations,"root",tmp_path)
    assert public.get(path).status_code==200
    response = public.get(path+"?usage=true")
    assert response.json()==dict(active=0,capacity=2,waiting=0)
    assert "no-store" in response.headers["cache-control"]
    assert public.post(path,json={}).status_code==403
    headers = {"x-dashboard":"operations"}
    assert public.post(path,json={"action":"order"},headers=headers).status_code==422
    assert public.post(path,json={"action":"trades","selected":"a"*64},headers=headers).status_code==409
    assert public.post(path,json={"action":"ask","question":"QQQ"},headers=headers).status_code==200


def test_archive_sync(tmp_path):
    import gzip
    import sqlite3
    from contextlib import closing
    start = datetime(2026,12,14,16,tzinfo=timezone.utc)
    quote = dict(contract=dict(contract_symbol="q"),ask_size=10,bid_size=12,bid=1,ask=1.05)
    forecast = dict(rank=1,strategy="short_put",net_pop=.85,expected_net_pnl=4,maximum_loss=200,
                    legs=[dict(id="q",side=-1,expiry="2026-12-18")])
    with closing(sqlite3.connect(tmp_path/"samples.sqlite")) as db,db:
        db.execute("CREATE TABLE samples(slot INTEGER PRIMARY KEY,payload BLOB)")
        for i in (100,101,102):
            data = dict(at=(start+timedelta(seconds=300*(i-100)+(60 if i==102 else 0))).isoformat(),
                        chain=dict(contracts=[quote]),forecasts=[forecast],prior_slot=i-1,
                        marks=[dict(rank=1,midpoint_pnl=3)])
            db.execute("INSERT INTO samples VALUES (?,?)",(i,gzip.compress(ops.encode(data).encode())))
    ops.sync(tmp_path)
    ops.sync(tmp_path)
    result = ops.results(tmp_path,0.)
    assert result["study"]["holdout"]["liquid"]["matched"]==1


def test_benchmark_abstention(monkeypatch):
    async def wrong(*args):
        return dict(source=1)
    monkeypatch.setattr(ops,"select_source",wrong)
    assert not asyncio.run(ops.regression())["passed"]


def test_selection_changed(public,monkeypatch):
    monkeypatch.setitem(app.dependency_overrides,get_current_user,lambda:{"iss":"test","sub":"owner"})
    monkeypatch.setattr(watch.broker,"authorized",lambda _:True)
    monkeypatch.setattr(watch.monitor,"status",lambda *_:dict(selected="a"*64))
    monkeypatch.setattr(watch.monitor,"revision",2)
    def changed(*args):
        watch.monitor.revision+=1
        return {"private":"secret"}
    monkeypatch.setattr(ops,"trades",changed)
    r=public.post("/dashboard/operations",json={"action":"trades","selected":"a"*64},
                  headers={"x-dashboard":"operations"})
    assert r.status_code==409 and "secret" not in r.text
