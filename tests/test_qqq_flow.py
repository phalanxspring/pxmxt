import asyncio
from contextlib import closing
from datetime import datetime,timezone,timedelta
import json
import sqlite3
from unittest.mock import AsyncMock

import httpx
import pytest

from app.analytics import qqq_flow as q
from app.services import flow_history as h, flow_stream as live, ai_research, option_depth, decision_desk

AT = datetime(2026,12,23,15,30,tzinfo=timezone.utc)
T = int(AT.timestamp())
BASE = "2026-12-23T15:30:00."


def test_no_future_or_simultaneous_quotes():
    quotes=[dict(t=BASE+"000000002Z",bp=10,ap=11,bs=10,**{"as":5})]
    trades=[dict(t=BASE+f"{i:09d}Z",p=11,x="X",s=100,i=i) for i in [1,2,3]]
    m=q.historical(trades,quotes,T*10**9,(T+1)*10**9)
    assert m["unknown"]==200 and m["delta"]==100 and m["pressure"] is None
    assert m["vpin"] is None and m["hawkes"] is None
    with pytest.raises(ValueError):
        q.historical(trades*2,quotes,T*10**9,(T+1)*10**9)


def test_signed_volume_and_hawkes():
    quotes=[dict(t=BASE+"000000000Z",bp=10,ap=11,bs=10,**{"as":5})]
    trades=[dict(t=BASE+f"{i:03d}Z",p=11,x="X",s=1000,i=i) for i in range(1,1000,10)]
    m=q.historical(trades,quotes,T*10**9,(T+1)*10**9)
    assert m["coverage"]==1 and m["vpin"]==1 and m["buckets"]==10
    assert m["absorption"] and m["hawkes"]["strong"]<0
    assert q.depth([(1,10,11,10,10),(2,10,11,15,8)])["ofi"]==7
    with pytest.raises(ValueError):
        q.depth([(1,11,10,10,10)])


def test_paging_and_permissions(tmp_path,monkeypatch):
    path=tmp_path/"keys"
    path.write_text('{"key":"test","secret":"test"}')
    path.chmod(0o644)
    with pytest.raises(ValueError):
        h.headers(path)
    path.chmod(0o600)
    assert len(h.headers(path))==2
    monkeypatch.setattr(h.time,"sleep",lambda x:None)
    def handler(req):
        assert req.url.host=="data.alpaca.markets" and req.url.params["feed"]=="sip"
        return httpx.Response(200,json=dict(symbol="QQQ",trades=[1],next_page_token="aa"))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError,match="Pagination"):
            h.events(client,"trades",AT,AT+timedelta(minutes=5))


def test_history_recovery_and_pair(tmp_path,monkeypatch):
    from app.services import qqq_history
    monkeypatch.setattr(qqq_history,"target",lambda now:AT.date())
    monkeypatch.setattr(h,"KEYS",tmp_path/"fake")
    assert h.step(tmp_path,AT)==300
    h.KEYS.touch()
    def failure(a,b):
        raise ValueError
    assert h.step(tmp_path,AT,failure)==60
    def success(a,b):
        assert int(b.timestamp())==T and (b-a).total_seconds()==300
        return dict(pressure=.5)
    assert h.step(tmp_path,AT,success)==10
    assert h.report(tmp_path)["pending"]==1
    with sqlite3.connect(tmp_path/decision_desk.FILE) as db:
        db.execute("CREATE TABLE studies(slot,day,body,close)")
        row=dict(expiry=str(AT.date()),strategy="bear_call",failures=[],commission=0,cash=30,
                 legs=[dict(units=-100,kind="call",strike=100),dict(units=100,kind="call",strike=101)])
        db.execute("INSERT INTO studies VALUES(?,?,?,?)",(T//300,str(AT.date()),json.dumps(
            dict(at=AT.isoformat(),rows=[row])),102))
    r=h.report(tmp_path)["paired"]
    assert r["baseline"]==-73.3 and r["filtered"]==0 and r["promotion"] is False
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","mock.invalid")
    ask=AsyncMock(side_effect=[TimeoutError(),dict(concern="coverage")])
    monkeypatch.setattr(ai_research,"ask",ask)
    with pytest.raises(TimeoutError):
        asyncio.run(h.review(tmp_path))
    assert h.report(tmp_path)["pending"]==1
    asyncio.run(h.review(tmp_path))
    assert h.report(tmp_path)["pending"]==0


def test_depth_and_futures(monkeypatch):
    monitor=live.Monitor()
    monkeypatch.setattr(live.time,"time",lambda:T)
    monkeypatch.setattr(live.index_futures,"context",lambda now:{"/NQ":{"mid":101}})
    monitor.receive(dict(content=[dict(key="QQQ",BOOK_TIME=T*1000,
        BIDS=[dict(BID_PRICE=10,TOTAL_VOLUME=30)],ASKS=[dict(ASK_PRICE=11,TOTAL_VOLUME=10)])]))
    for root in ("/NQ","/ES"):
        for i in (1,0):
            monitor.receive(dict(content=[dict(key=root,QUOTE_TIME_MILLIS=(T-i)*1000,
                BID_PRICE=100-i,ASK_PRICE=102-i,TOTAL_VOLUME=21-i)]))
    sample=monitor.snapshot(T)
    assert sample["nasdaq"]["imbalance"]==.5
    assert sample["futures"]["/NQ"]["volume"]==1 and "/ES" not in sample["futures"]
    assert not monitor.snapshot(T+16)


def test_readonly_socket(tmp_path,monkeypatch):
    import schwab.streaming
    calls=[]
    class Stream:
        def __init__(self,client):
            self._socket=AsyncMock()
        def add_nasdaq_book_handler(self,h): pass
        def add_level_one_futures_handler(self,h): pass
        def add_options_book_handler(self,h): pass
        async def login(self,*a): pass
        async def nasdaq_book_subs(self,names): calls.append(names)
        async def level_one_futures_subs(self,names): calls.append(names)
        async def options_book_subs(self,names): calls.append(names)
        async def handle_message(self): raise ConnectionError
    monkeypatch.setattr(schwab.streaming,"StreamClient",Stream)
    monkeypatch.setattr(option_depth,"_preferences",lambda:None)
    monkeypatch.setattr(live,"enabled",lambda *a:True)
    monkeypatch.setattr(live,"_selection",(0,()))
    live.select(dict(at=datetime.now(timezone.utc).isoformat(),forecasts=[
        dict(legs=[dict(id="QQQ   "+str(i)) for i in range(9)])]))
    with pytest.raises(ConnectionError):
        asyncio.run(live.listen(tmp_path))
    assert calls[:2]==[["QQQ"],["/NQ","/ES"]] and len(calls[2])==6
    assert option_depth.shared is None and not live.context(T)
    assert h.report(tmp_path)["stream"]["sample"]=={}


def test_visible_cost_rejects_shallow_books():
    book=dict(BIDS=[dict(BID_PRICE=.2,TOTAL_VOLUME=5)],
              ASKS=[dict(ASK_PRICE=.22,TOTAL_VOLUME=2),dict(ASK_PRICE=.24,TOTAL_VOLUME=3)])
    assert q.sweep(book)==16
    assert q.sweep(book,6) is None
    assert q.sweep(book,1)==2


def test_foreground_options_excluded_from_background(monkeypatch):
    monitor=live.Monitor()
    monkeypatch.setattr(live.time,"time",lambda:T)
    monitor.options.names=("SPY","QQQ   A","QQQ   B")
    monitor.research_names=("QQQ   A",)
    message=dict(content=[dict(key=name,BOOK_TIME=T*1000,BIDS=[dict(BID_PRICE=1,TOTAL_VOLUME=10)],
        ASKS=[dict(ASK_PRICE=2,TOTAL_VOLUME=10)]) for name in monitor.options.names])
    monitor.receive(message)
    monitor.options.receive(message)
    assert len(monitor.options.books)==3
    assert list(monitor.books)==["QQQ   A"]
    assert monitor.snapshot(T)["option_books"]==1
    monitor.research_names=()
    assert monitor.snapshot(T)=={}


def test_directional_diagnostic_only(tmp_path):
    with closing(h.history.ledger(tmp_path)) as src,src:
        src.execute("INSERT INTO sessions VALUES(?,?,?,?,?)",("QQQ",str(AT.date()),
            json.dumps([[T-300,0,0,0,100],[T,0,0,0,101]]),102,0))
    with closing(h.ledger(tmp_path)) as db,db:
        for offset in (0,300):
            db.execute("INSERT INTO windows VALUES(?,?,1,'complete',?,NULL)",
                       (T+offset,str(AT.date()),json.dumps(dict(pressure=.7))))
    result=h.report(tmp_path)
    assert result["validation"]==dict(days=1,observations=1,hits=1)
    assert result["paired"] is None


def test_busy_window_and_new_limit(monkeypatch):
    monkeypatch.setattr(h.time,"sleep",lambda x:None)
    def handler(req):
        i=int(req.url.params.get("page_token","0"))
        token=str(i+1) if i<12 or "quotes" in req.url.path else None
        return httpx.Response(200,json=dict(symbol="QQQ",trades=[i],quotes=[i],next_page_token=token))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert list(h.pages(client,"trades",AT,AT+timedelta(minutes=5)))==list(range(13))
        with pytest.raises(ValueError,match="Incomplete"):
            list(h.pages(client,"quotes",AT,AT+timedelta(minutes=5)))


def test_invalid_quote_does_not_reuse_previous_touch():
    quotes=[dict(t=BASE+str(i)+"Z",bp=10,ap=p,bs=10,**{"as":5}) for i,p in [(1,11),(2,10)]]
    trades=[dict(t=BASE+"3Z",p=11,x="Q",s=100,i=1)]
    m=q.historical(iter(trades),iter(quotes),T*10**9,(T+1)*10**9)
    assert m["unknown"]==100 and m["invalid"]==1 and m["book"]["updates"]==1
