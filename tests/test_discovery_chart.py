from app.services import discovery_chart as chart
import pytest


def test_completed_and_ordered():
    row = dict(open=10,close=11,high=12,low=9,volume=30)
    data = dict(symbol="QQQ",candles=[dict(row,datetime=t) for t in (120000,60000,180000)])
    data["candles"].append(dict(row,datetime=0,low=11))
    assert chart.normalize(data,"QQQ",185000)==[[t,10,12,9,11,30] for t in (60000,120000)]
    with pytest.raises(ValueError):
        chart.normalize(data,"ABC",185000)
    data["candles"].append(data["candles"][0])
    with pytest.raises(ValueError):
        chart.normalize(data,"QQQ",185000)


def test_cache_fallback(monkeypatch):
    calls=[]
    monkeypatch.setattr(chart,"_cache",{})
    monkeypatch.setattr(chart,"_last",-100)
    def fetch(symbol,now):
        calls.append(symbol)
        return dict(symbol=symbol,candles=[])
    monkeypatch.setattr(chart,"fetch",fetch)
    for symbol in ("../","QQQ","QQQ","SPY"):
        assert chart.recent(symbol)==[]
    assert calls==["QQQ"]


def test_offline_history_is_symbol_and_time_bounded(monkeypatch):
    now = int(chart.time.time()*1000)
    last = [now-600000,10,12,9,11,30]
    old = [now-8*86400000,10,12,9,11,30]
    monkeypatch.setattr(chart,"_cache",{"QQQ":(-100,[old,last])})
    monkeypatch.setattr(chart,"_last",-100)
    def offline(*args):
        raise TimeoutError
    monkeypatch.setattr(chart,"fetch",offline)
    assert chart.recent("QQQ")==[last]
    assert chart.recent("SPY")==[]
    assert chart.recent("QQQ")==[last]


def test_session_prices():
    from datetime import datetime
    def t(s):
        return datetime.fromisoformat("2026-12-"+s+"-05:00")
    def row(s,price,v=2):
        return [int(t(s).timestamp()*1000),price,price,price,price,v]
    rows=[row("24T09:29",100),row("24T12:59",101),row("24T13:00",102),
          row("24T20:00",103),row("25T09:20",104),row("28T03:59",105),
          row("28T04:00",106),row("28T04:01",107,0),row("28T04:02",108)]
    result=chart.sessions(rows,t("28T04:02"))
    assert {k:v['price'] for k,v in result['prices'].items()}==dict(close=101,premarket=106,after=102)
    assert result['prices']['close']['at']==int(t("24T13:00").timestamp()*1000)
    assert [int(t("28T04:00").timestamp()*1000),int(t("28T09:30").timestamp()*1000)] in result['windows']
    assert chart.sessions(rows,t("28T04:00"))['prices']['premarket'] is None
    assert chart.sessions(rows,t("28T15:59"))['prices']['close']['price']==101
    assert chart.sessions(rows,t("28T16:00"))['prices']==dict(close=None,premarket={'price':108,'at':int(t("28T04:03").timestamp()*1000)},after=None)


def test_summer_hours():
    from datetime import datetime
    at=datetime.fromisoformat("2026-07-06T20:00:00+00:00")
    stamp=int(at.timestamp()*1000)
    prices=chart.sessions([[stamp-60000,1,1,1,1,1],[stamp,2,2,2,2,1]],at)['prices']
    assert prices['close']==dict(price=1,at=stamp)
    assert prices['after'] is None
