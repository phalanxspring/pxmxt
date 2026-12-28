import asyncio
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest
from app.api.auth import get_current_user
from app.data.providers import schwab_auth
from app.database.repositories.research import owner_key
from app.main import app
from app.services import position_watch as w
from tests.test_hosted import public
from tests.test_ticket_broker import OWNER, response

NOW = datetime(2026, 12, 14, 16, tzinfo=timezone.utc)
SYM = "SPY   261218P00100000"
USER = owner_key(OWNER)


def quote(name, value, at=NOW):
    return dict(symbol=name, realtime=True, quote=dict(bidPrice=value-.01, askPrice=value+.01,bidSize=3,askSize=3,
                                                        quoteTime=at.timestamp()*1000))


def make(at=NOW):
    position = w.holding(dict(instrument=dict(assetType="OPTION",symbol=SYM, underlyingSymbol="SPY"),
                              averagePrice=2, shortQuantity=1, longQuantity=0, shortOpenProfitLoss=10))
    return "1234", at.timestamp(), [(position,"SPY",w.parse_option_symbol(SYM))], {
        SYM:quote(SYM,1.9,at),"SPY":quote("SPY",101,at)}, 0


def test_marks_and_freshness():
    snapshot = make()
    first = w.evaluate(snapshot, [], NOW)["rows"]
    assert first[0]["signal"]=="roll" and first[0]["pnl"]==10
    later = NOW+timedelta(seconds=15)
    changed = make(later)
    changed[3]["SPY"] = quote("SPY",100,later)
    second = w.evaluate(changed, first, later)["rows"][0]
    assert len(second["profits"])==len(second["prices"])==2
    assert second["metrics"]["move"]<0
    assert w.evaluate(snapshot,first,NOW+timedelta(seconds=31))["rows"][0]["signal"]=="unavailable"
    assert w.evaluate(snapshot,first,NOW+timedelta(hours=6))["state"]=="closed"
    snapshot[3][SYM]["realtime"]=False
    assert w.evaluate(snapshot,first,NOW)["rows"][0]["signal"]=="unavailable"
    assert not w.evaluate(("1234",later.timestamp(),[],{},0),first,later)["rows"]


def test_safe_review(monkeypatch):
    rows=w.evaluate(make(), [], NOW)["rows"]
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","192.168.0.1")
    monkeypatch.setattr(w, "time", NS(time=lambda: NOW.timestamp()))
    model=AsyncMock(return_value='{"reviews":["roll"]}')
    monkeypatch.setattr(w.live_analysis,"_completion",model)
    asyncio.run(w.review(rows))
    assert rows[0]["ai"]=="roll"
    metrics=json.loads(model.await_args.args[1]["messages"][1]["content"])[0]
    assert set(metrics)=={"side","kind","dte","move","distance","return_pct","spread","itm","related","declining","profit_window"}
    assert "SPY" not in str(model.await_args)
    rows[0]["ai"]=None
    model.return_value='{"reviews":["submit"]}'
    asyncio.run(w.review(rows))
    assert rows[0]["ai"] is None


def test_private_choice_and_pause(public, monkeypatch, tmp_path):
    monkeypatch.setattr(w.broker,"HOME",tmp_path)
    (tmp_path/"ticket-owner").write_text(USER)
    monitor=w.Monitor()
    monkeypatch.setattr(w,"monitor",monitor)
    client=Mock(spec=["get_account_numbers","get_account","get_quotes","Account"])
    client.get_account_numbers.return_value=response([dict(accountNumber="12345678",hashValue="PRIVATE123")])
    client.get_account.return_value=response(dict(securitiesAccount=dict(accountNumber="12345678",positions=[
        dict(instrument=dict(assetType="EQUITY",symbol="SPY"),longQuantity=2,shortQuantity=0,
             averagePrice=100,longOpenProfitLoss=2)])))
    client.get_quotes.return_value=response({"SPY":quote("SPY",101)})
    monkeypatch.setattr(schwab_auth,"get_schwab_client",lambda:client)
    path="/dashboard/holdings"
    assert public.get(path).status_code==401
    monkeypatch.setitem(app.dependency_overrides,get_current_user,lambda: OWNER)
    choice=w.broker.read(client,USER)["accounts"][0]
    def post(**body):
        return public.post(path,json=body,headers={"x-dashboard":"holdings"})
    assert post(handle="0"*64).status_code==409
    assert post(handle=choice["id"]).json()["selected"]==choice["choice"]
    assert "PRIVATE123" not in (tmp_path/"holding-watch").read_text()
    restored=w.Monitor()
    restored.restore()
    assert restored.status(USER)["running"]
    asyncio.run(monitor.cycle())
    assert public.get(path+"?full=true").json()["rows"][0]["pnl"]==2
    assert "rows" not in public.get(path).json()
    assert post(running=False).json()["state"]=="paused"
    assert "rows" not in public.get(path+"?full=true").json()
    restored.restore()
    assert not restored.status(USER)["running"]
    monkeypatch.setitem(app.dependency_overrides,get_current_user,lambda:dict(OWNER,sub="bob"))
    assert public.get(path).status_code==post(running=True).status_code==403


def test_profit_and_loss_notifications(monkeypatch):
    monitor=w.Monitor()
    monkeypatch.setattr(w,"time",NS(time=lambda:NOW.timestamp()))
    rows=[]
    for index, pnl in enumerate([10,9,6,-1]):
        at=NOW+timedelta(seconds=index*15)
        snapshot=make(at)
        h,root,option=snapshot[2][0]
        snapshot[2][0]=(h.model_copy(update={"unrealized_pnl":pnl}),root,option)
        report=w.evaluate(snapshot,rows,at)
        monitor.notify(report)
        rows=report["rows"]
    assert [e["kind"] for e in monitor.events]==["declining","profit_window"]
    assert rows[0]["signal"]=="close"
    assert not rows[0]["metrics"]["profit_window"]
    assert monitor.events[0]["previous"]==9
    monitor.notify(w.evaluate(make(),[],NOW+timedelta(seconds=35)))
    assert not monitor.active
    assert len(monitor.events)==2


def test_continuous_worker_after_restore(monkeypatch,tmp_path):
    monkeypatch.setattr(w.broker,"HOME",tmp_path)
    (tmp_path/"ticket-owner").write_text(USER)
    w.persist(USER,dict(binding="a"*64,suffix="1234",running=True))
    calls=Mock(return_value=make())
    monkeypatch.setattr(w,"collect",calls)
    async def scenario():
        monitor=w.Monitor()
        worker=asyncio.create_task(monitor.run())
        try:
            for _ in range(80):
                await asyncio.sleep(.01)
                if monitor.data:
                    break
            assert monitor.status(USER,True)["rows"][0]["symbol"]==SYM
            assert not monitor.status("other",True)["running"]
            await monitor.configure(USER,running=False)
            assert not monitor.status(USER,True)["running"]
            calls.assert_called_once()
        finally:
            worker.cancel()
            with pytest.raises(asyncio.CancelledError):
                await worker
    asyncio.run(scenario())


def test_profit_requires_displayed_size_and_no_alert_on_incomplete_inventory():
    snapshot=make()
    snapshot[3][SYM]["quote"]["askSize"]=0
    report=w.evaluate(snapshot,[],NOW)
    assert not report["rows"][0]["metrics"]["profit_window"]
    partial=w.evaluate((*make()[:-1],1),[],NOW)
    assert partial["rows"][0]["signal"]=="unavailable"
    changed=make()
    h,root,option=changed[2][0]
    changed[2][0]=(h.model_copy(update={"quantity":-2}),root,option)
    new=w.evaluate(changed,report["rows"],NOW)
    assert len(new["rows"][0]["profits"])==1


def test_real_request_shape_mocked_worker_lifecycle(monkeypatch,tmp_path):
    monkeypatch.setattr(w.broker,"HOME",tmp_path)
    (tmp_path/"ticket-owner").write_text(USER)
    monkeypatch.setattr(w,"time",NS(time=lambda: NOW.timestamp()))
    client=Mock(spec=["get_account_numbers","get_account","get_quotes","Account"])
    client.get_account_numbers.return_value=response([dict(accountNumber="12345678",hashValue="PRIVATE123")])
    client.get_account.return_value=response(dict(securitiesAccount=dict(accountNumber="12345678",positions=[
        dict(instrument=dict(assetType="OPTION",symbol=SYM,underlyingSymbol="SPY"),longQuantity=0,
             shortQuantity=1,averagePrice=2,shortOpenProfitLoss=10)])))
    client.get_quotes.return_value=response(make()[3])
    monkeypatch.setattr(schwab_auth,"get_schwab_client",lambda:client)
    snapshot=w.collect(USER,w.broker.binding(USER,"PRIVATE123"))
    assert set(client.get_quotes.call_args.args[0])=={"SPY",SYM}
    assert w.evaluate(snapshot,[],NOW)["rows"][0]["signal"]=="roll"
    monitor=w.Monitor()
    monitor.owner=USER
    monitor.selection={"binding":"a"*64,"suffix":"5678","running":True}
    monitor.data=w.evaluate(snapshot,[],NOW)
    monitor.notify(monitor.data)
    assert monitor.status(USER)["count"]==1
    monkeypatch.setattr(w,"time",NS(time=lambda:NOW.timestamp()+31))
    assert monitor.status(USER)["count"]==0
    assert monitor.status(USER,True)["rows"][0]["signal"]=="unavailable"


def test_sanitized_position_failures_and_recovery(monkeypatch,caplog):
    monitor=w.Monitor()
    monitor.owner=USER
    monitor.selection=dict(binding="a"*64,suffix="1234",running=True)
    request=w.httpx.Request("GET","https://example.invalid/private")
    exc=w.httpx.HTTPStatusError("sensitive",request=request,response=w.httpx.Response(502))
    monkeypatch.setattr(w,"collect",Mock(side_effect=[exc,w.InventoryError("positions_omitted"),
                                                       ("1234",NOW.timestamp(),[],{},0)]))
    for expected in ["http_502","positions_omitted"]:
        assert asyncio.run(monitor.cycle())==60
        assert monitor.data==dict(state="unavailable",failure=expected)
    asyncio.run(monitor.cycle())
    assert monitor.data["rows"]==[] and "failure" not in monitor.data
    assert "private" not in caplog.text and "sensitive" not in caplog.text


def test_omitted_positions_not_counted_as_empty(monkeypatch):
    client=Mock()
    monkeypatch.setattr(w,"client_for",lambda owner:client)
    monkeypatch.setattr(w.broker,"mapped_accounts",lambda *_:{"test":("12345678","test")})
    account=dict(accountNumber="12345678")
    monkeypatch.setattr(w.broker,"fetch",lambda *_args,**_kwargs:dict(securitiesAccount=account))
    with pytest.raises(w.InventoryError,match="positions_omitted"):
        w.collect(USER,w.broker.binding(USER,"test"))
    account["positions"]=[]
    assert w.collect(USER,w.broker.binding(USER,"test"))[2]==[]
