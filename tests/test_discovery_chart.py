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
