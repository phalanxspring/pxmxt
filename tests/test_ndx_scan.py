"""Isolated regular-session NDX scanner and sanitized error evidence."""
import asyncio
from contextlib import closing
from datetime import date
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from app.services import session_paper as p

DAY = date(2026,12,16)
SESSION = p.get_market_session(p.MarketCalendar.NYSE, DAY)
NOW = SESSION.market_open.timestamp()+30
SLOT = int(NOW//300)


def index_chain():
    calls = {}
    for strike,bid in [(601,1.30),(602,1.00)]:
        calls[str(strike)] = [dict(
            symbol=f"NDXP  261216C{strike*1000:08d}",optionRoot="NDXP",
            multiplier=100,nonStandard=False,mini=False,settlementType="P",
            putCall="CALL",strikePrice=strike,daysToExpiration=0,volatility=10,
            bid=bid,ask=bid+.02,bidSize=10,askSize=10,quoteTimeInLong=NOW*1000)]
    return dict(symbol="$NDX",status="SUCCESS",isDelayed=False,underlyingPrice=600,
                underlying=dict(symbol="$NDX",quoteTime=NOW*1000),
                callExpDateMap={str(DAY)+":0":calls},putExpDateMap={})


@pytest.fixture
def scan(tmp_path, monkeypatch):
    (tmp_path/"enabled").touch()
    monkeypatch.setattr(p,"time",SimpleNamespace(time=lambda:NOW))
    monkeypatch.setattr(p,"ndx_quote",Mock(return_value={}))
    ask=AsyncMock(return_value={"bear_call":"include"})
    monkeypatch.setattr(p.ai,"ask",ask)
    def run(*responses):
        chain=Mock(side_effect=responses)
        monkeypatch.setattr(p,"ndx_chain",chain)
        for _ in range(2):
            asyncio.run(p.scan(tmp_path,"NDX",SESSION,SLOT))
        with closing(p.read(tmp_path/p.FILE)) as db:
            state,raw=db.execute("SELECT state,details FROM scans").fetchone()
            count=db.execute("SELECT count(*) FROM signals").fetchone()[0]
        return state,json.loads(raw or "{}"),count,chain,ask
    return run


def test_ndxp_review(scan):
    state,data,count,chain,ask=scan(index_chain())
    assert state=="reviewed" and count==1 and data["bear_call"]=="pending"
    chain.assert_called_once_with(DAY)
    assert ask.await_count==1 and ask.await_args.args[2]["ticker"]=="NDX"
    assert data["_index"]["verdicts"]=={"bear_call":"include"}
    assert data["_index"]["eligible_books"]==2


def test_stale_index(scan):
    raw=index_chain()
    raw["underlying"]["quoteTime"]-=16000
    state,data,count,chain,ask=scan(raw)
    assert state=="no eligible candidates" and not data["_index"]["fresh_spot"]
    assert not count and not ask.await_count


def error(code,headers=None):
    req=httpx.Request("GET","https://example.invalid/private")
    return httpx.HTTPStatusError("secret",request=req,response=httpx.Response(code,headers=headers))


@pytest.mark.parametrize("code",[400,401,403,404,429])
def test_failure(scan,code):
    state,data,count,chain,ask=scan(error(code))
    assert state==f"data unavailable · HTTP {code}"
    assert "secret" not in str(data) and "private" not in str(data)
    assert not count and not ask.await_count and chain.call_count==1


@pytest.mark.parametrize("code",[408,500,502,503,504])
def test_recover_once(scan,monkeypatch,code):
    sleep=AsyncMock()
    monkeypatch.setattr(p.asyncio,"sleep",sleep)
    state,data,count,chain,ask=scan(error(code,{"Retry-After":"4"}),index_chain())
    sleep.assert_awaited_once_with(4)
    assert chain.call_count==2 and ask.await_count==1 and count==1
    assert data["_index"]["retry_after_http"]==code and state=="reviewed"


def test_terminal_failure(scan,monkeypatch):
    monkeypatch.setattr(p.asyncio,"sleep",AsyncMock())
    state,data,count,chain,ask=scan(error(502),error(503))
    assert state=="data unavailable · HTTP 503" and data["_index"]["retry_after_http"]==502
    assert chain.call_count==2 and not count and not ask.await_count


def test_long_backoff(scan):
    state,_,_,chain,_=scan(error(503,{"Retry-After":"90"}))
    assert state=="data unavailable · HTTP 503" and chain.call_count==1


def test_pause_during_retry(scan,monkeypatch,tmp_path):
    async def pause(seconds):
        (tmp_path/"pause-auto-paper").touch()
    monkeypatch.setattr(p.asyncio,"sleep",pause)
    state,_,_,chain,_=scan(error(502))
    assert state=="data unavailable · HTTP 502" and chain.call_count==1


def test_filter_accounting(scan):
    chain=index_chain()
    calls=chain["callExpDateMap"][str(DAY)+":0"]
    calls["601"][0]["bidSize"]=0
    calls["602"][0]["quoteTimeInLong"]-=16000
    state,data,count,_,ask=scan(chain)
    audit=data["_index"]
    assert audit["books"]=={"displayed size":1,"quote age":1}
    assert not audit["candidates"] and not count and not ask.await_count


def test_first_failure_and_qualification(scan):
    chain=index_chain()
    state,data,count,_,ask=scan(chain)
    audit=data["_index"]
    assert audit["books"]=={"eligible":2}
    assert audit["candidates"]["bear_call"]=={"qualified":1}
    assert audit["candidates"]["short_call"]=={"unbounded short call":2}
    assert sum(sum(counts.values()) for counts in audit["candidates"].values())==6


def test_metadata_accounting(scan):
    chain=index_chain()
    chain["callExpDateMap"][str(DAY)+":0"]["602"][0]["settlementType"]="AM"
    _,data,_,_,_=scan(chain)
    assert data["_index"]["metadata"]=={"root or settlement":1}


def test_completed_position_is_separate(tmp_path):
    from tests.test_session_paper import open_case,T
    open_case(tmp_path)
    with closing(p.ledger(tmp_path)) as db,db:
        db.execute("update trials set reason='profit target',closed=?,net=12.5",(T+20,))
    result=p.open_holdings(tmp_path,T+21)
    assert not result["positions"]
    assert len(result["closed"])==1 and result["closed"][0]["net"]==12.5


def test_index_last_rescues_stale_chain(scan,monkeypatch):
    raw=index_chain()
    raw["underlying"]["quoteTime"]=0
    lookup=Mock(return_value={"$NDX":dict(symbol="$NDX",assetMainType="INDEX",realtime=True,
                   quote=dict(tradeTime=NOW*1000-250,lastPrice=600))})
    monkeypatch.setattr(p,"ndx_quote",lookup)
    state,data,n,chain,ask=scan(raw)
    assert state=="reviewed" and n==1 and ask.await_count==1
    lookup.assert_called_once_with(DAY)
    assert data["_index"]["spot_source"]=="index last"


@pytest.mark.parametrize("bad",[
    dict(realtime=False),dict(delayed=True),dict(symbol="QQQ"),dict(assetMainType="EQUITY"),
    dict(quote=dict(lastPrice=600,tradeTime=NOW*1000-16000)),
    dict(quote=dict(lastPrice=600,quoteTime=NOW*1000)),
    dict(quote=dict(lastPrice=600,tradeTime=NOW*1000+1)),
    dict(quote=dict(lastPrice=0,tradeTime=NOW*1000))])
def test_reject_unsafe_index_quote(scan,monkeypatch,bad):
    raw=index_chain()
    raw["underlying"].pop("quoteTime")
    item=dict(symbol="$NDX",assetMainType="INDEX",realtime=True,
              quote=dict(tradeTime=NOW*1000,lastPrice=600))
    item.update(bad)
    monkeypatch.setattr(p,"ndx_quote",Mock(return_value={"$NDX":item}))
    state,data,n,_,ask=scan(raw)
    assert state=="no eligible candidates" and n==0 and not ask.await_count
    assert not data["_index"]["fresh_spot"]


def test_index_last_never_retries_chain(scan,monkeypatch):
    raw=index_chain()
    raw["underlying"]["quoteTime"]=0
    lookup=Mock(side_effect=error(502))
    monkeypatch.setattr(p,"ndx_quote",lookup)
    state,data,n,chain,ask=scan(raw)
    assert chain.call_count==lookup.call_count==1 and n==0 and not ask.await_count
    assert state=="data unavailable · HTTP 502"


def test_no_extra_request_for_fresh_index(scan):
    scan(index_chain())
    p.ndx_quote.assert_not_called()


@pytest.mark.parametrize("code,retries", [(503,1),(401,0),(429,0),(400,0)])
def test_alternate_oauth_transport(scan,monkeypatch,code,retries):
    transport=pytest.importorskip("httpx2")
    monkeypatch.setattr(p.asyncio,"sleep",AsyncMock())
    response=transport.Response(code,request=transport.Request("GET","https://example.invalid/private"))
    with pytest.raises(transport.HTTPStatusError) as caught:
        response.raise_for_status()
    state,data,_,chain,_=scan(caught.value,index_chain())
    assert chain.call_count==1+retries
    assert state==("reviewed" if retries else f"data unavailable · HTTP {code}")
    assert "private" not in str(data)
