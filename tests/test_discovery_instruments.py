from datetime import date
import pytest

from app.services import discovery_instruments as d

DAY = date(2026,12,16)
T = d.get_market_session(d.MarketCalendar.NYSE, DAY).market_open.timestamp()+60


def test_index(monkeypatch):
    raw=dict(symbol="$NDX",underlying=dict(symbol="$NDX",quoteTime=T*1000),
             underlyingPrice=600,status="SUCCESS",isDelayed=False,putExpDateMap={})
    row=dict(symbol="NDXP  261216C00601000",optionRoot="NDXP",nonStandard=False,mini=False,
             multiplier=100,putCall="CALL",settlementType="P",daysToExpiration=0,strikePrice=601,
             volatility=12,quoteTimeInLong=T*1000,bid=1.3,ask=1.32,bidSize=10,askSize=10)
    other=dict(row,symbol="NDXP  261216C00602000",strikePrice=602,bid=1,ask=1.02)
    raw["callExpDateMap"]={str(DAY)+":0":{"601.0":[row],"602.0":[other]}}
    assert any(x["strategy"]=="bear_call" for x in d.candidates(raw,DAY,DAY,T))
    assert not d.candidates(raw,DAY,DAY,T+16)
    with pytest.raises(ValueError):
        d.candidates(dict(raw,isDelayed=True),DAY,DAY,T)
    row["settlementType"]="AM"
    assert not d.candidates(raw,DAY,DAY,T)


def test_symbol(monkeypatch):
    monkeypatch.setattr(d,"request",lambda method,symbol,**kw:(symbol,kw))
    d.chain.cache_clear()
    assert d.chain(DAY,DAY,1)==("$NDX",dict(strike_count=32,include_underlying_quote=True,
                                         from_date=DAY,to_date=DAY))
    d.chain.cache_clear()
    monkeypatch.setattr(d,"request",lambda m,s:{s:dict(symbol=s,reference=dict(description="Apple Inc."))})
    assert d.name("AAPL",1)=="Apple Inc."
    d.name.cache_clear()


def test_futures(monkeypatch,tmp_path):
    f=d.index_futures
    monkeypatch.setattr(f,"ROOT",tmp_path)
    monkeypatch.setattr(f,"request",lambda:None)
    monkeypatch.setattr(f,"context",lambda now:{"/NQ":dict(contract="/NQH27",mid=20000,at=T)})
    assert d.futures("/NQ",T)["points"]==[(int(T*1000),20000)]
    assert not d.futures("/ES",T)["points"]
