import asyncio
from contextlib import closing
from datetime import datetime,timezone,timedelta
import json
from unittest.mock import AsyncMock

import pytest

from app.analytics import economy as m
from app.services import economy as e, economic_sources as sources, qqq_history as h
from tests.test_historical_qqq import DAY,SESSION,series

NOW = datetime(2026,12,16,23,tzinfo=timezone.utc)


def test_roster():
    assert len(m.UNIVERSE)==len(set(m.UNIVERSE))==155
    assert len(m.members("2026-04-01"))==101
    assert "SNDK" not in m.members("2026-04-19")
    assert "TEAM" not in m.members("2026-04-20")
    assert "MRNA" in m.members("2026-10-09")
    assert "MRNA" not in m.members("2026-10-08")
    assert not m.members("2027-01-01")


def test_public():
    csv="DATE,CLOSE\n12/16/2026,25\n12/17/2026,29"
    assert sources.parse("VXN",csv,DAY,DAY)=={("VXN",str(DAY)):25}
    for raw in (csv.replace("25","nan"),csv+"\n12/16/2026,25"):
        with pytest.raises(ValueError):
            sources.parse("VXN",raw,DAY,DAY)
    xml="<r><properties><NEW_DATE>2026-12-16</NEW_DATE><BC_2YEAR>3.6</BC_2YEAR></properties></r>"
    assert sources.parse("Treasury 2026",xml,DAY,DAY)=={("2Y",str(DAY)):3.6}
    with pytest.raises(ValueError):
        sources.parse("Treasury 2026","<!DOCTYPE foo>"+xml,DAY,DAY)
    data=dict(status="REQUEST_SUCCEEDED",Results=dict(series=[dict(seriesID="LNS14000000",
        data=[dict(year="2026",period="M11",value="4.5")])]))
    assert sources.parse("Unemployment",json.dumps(data),DAY-timedelta(days=60),DAY)=={("Unemployment","2026-11-01"):4.5}


def synthetic(day,close=600):
    bars = [dict(timestamp=b.timestamp,open=600,close=600,high=601,low=599,volume=10)
            for b in series(SESSION)]
    q = [[b["timestamp"].timestamp(),600,601,599,600,10] for b in bars]
    return day,bars,close,{s:q for s in (*m.members(day),"QQQ","XLK","XLP")},{}


def test_temporal_separation():
    sample = [synthetic(str(d)) for d in sorted(h.days(DAY))[-55:]]
    normal = m.compare(sample)
    changed = m.compare(sample[:-1]+[synthetic(str(DAY),700)])
    assert normal["tests"] and normal["selected"]>0
    assert normal["latest"]["picks"]==changed["latest"]["picks"]
    a,b = [body["latest"]["cases"][0] for body in (normal,changed)]
    assert a["close"]==b["close"] and a["touch"]==b["touch"]
    assert a["observed_safe"]!=b["observed_safe"]
    assert max(a["analogs"])<str(DAY)
    assert a["time"]=="10:00"
    with pytest.raises(ValueError):
        m.compare(sample[::-1])


def test_missing_and_future_bars():
    day,_,_,bars,_ = synthetic(str(DAY))
    signals,values = m.snapshot(day,bars,5,{})
    assert "VXN" not in signals and values["matched"]==101
    bars["QQQ"][6][4]=1200
    assert m.snapshot(day,bars,5,{})==(signals,values)
    assert not m.snapshot(day,{"QQQ":bars["QQQ"]},5,{})[0]


def test_daily():
    rows = [(s,str(i).zfill(2),100+i) for i in range(30) for s in ("QQQ","TLT")
            if i!=15 or s!="TLT"]
    study, = m.daily_study(rows)
    assert study["n"]==27 and study["matched"]==pytest.approx(1.)
    assert m.correlation([(1,2)]*30) is None


def test_ingestion_and_retry(tmp_path,monkeypatch):
    bars = series(SESSION)
    with closing(h.ledger(tmp_path)) as db:
        h.download(db,"QQQ",{DAY:SESSION},1,lambda *a:(bars,[bars[-1]]))
    monkeypatch.setattr(e,"planned",lambda d:["VXN","Daily QQQ","XLK"])
    def macro(*a):
        return {("VXN","2026-12-15"):20,("VXN",str(DAY)):30,("CPI","2026-12-15"):1}
    def step(now):
        return e.step(tmp_path,now,lambda *a:(bars,[]),lambda *a:[bars[-1]],macro)
    assert step(SESSION.market_open)==300
    assert [step(NOW+timedelta(seconds=i)) for i in range(4)]==[5,5,5,600]
    r = h.report(tmp_path)["economy"]
    assert r["results"]["latest"]["public"]=={"VXN":20}
    assert r["coverage"][0][:2]==("XLK",1)
    assert r["results"]["shadow"]
    with closing(e.ledger(tmp_path)) as db:
        assert not e.next_job(db,DAY,NOW.timestamp()+100)
        assert e.next_job(db,DAY,NOW.timestamp()+3700)=="XLK"
        e.ingest(db,"VXN",DAY,10,None,None,macro)
        assert db.execute("SELECT count(*) FROM vintages").fetchone()[0]==3
        assert e.ingest(db,"VXN",DAY,11,None,None,lambda *a:{("VXN",str(DAY)):33})[1]==1
        assert db.execute("SELECT count(*) FROM vintages").fetchone()[0]==4
    assert step(NOW+timedelta(seconds=3700))==5
    assert step(NOW+timedelta(seconds=8000))==600


def test_review(tmp_path,monkeypatch):
    from app.services import ai_research
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","invalid")
    monkeypatch.setattr(h,"target",lambda _:DAY)
    ask = AsyncMock(return_value=dict(study="Breadth",caution="touch risk"))
    monkeypatch.setattr(ai_research,"ask",ask)
    with closing(e.ledger(tmp_path)) as db:
        with db:
            db.execute("INSERT INTO runs(day,created,body) VALUES(?,?,?)",
                       (str(DAY),1,h.encode(dict(latest={},tests=[dict(name="Breadth")]))))
        (tmp_path/"pause-ai").touch()
        asyncio.run(e.review(tmp_path))
        ask.assert_not_called()
        (tmp_path/"pause-ai").unlink()
        for _ in range(2):
            asyncio.run(e.review(tmp_path))
        ask.assert_awaited_once()
        assert "Breadth" in db.execute("SELECT review FROM runs").fetchone()[0]


def test_transient_failure_keeps_dates_retryable(tmp_path,monkeypatch):
    with closing(h.ledger(tmp_path)):
        pass
    monkeypatch.setattr(e,"planned",lambda _:["XLK"])
    def fail(*args):
        raise TimeoutError()
    assert e.step(tmp_path,NOW,fetch=fail)==90
    with closing(e.ledger(tmp_path)) as db:
        assert not db.execute("SELECT * FROM imports").fetchall()
        assert e.next_job(db,DAY,NOW.timestamp()+3601)=="XLK"
    assert e.step(tmp_path,NOW+timedelta(hours=2),fetch=fail)==90
    assert e.step(tmp_path,NOW+timedelta(hours=4),fetch=fail)==600


def test_scope_and_data_size():
    assert set(m.UNIVERSE).isdisjoint(h.SYMBOLS)
    assert len(e.planned(DAY))==173
    with pytest.raises(ValueError):
        e.daily_lookup("AAPL",DAY,DAY)
    day, bars, close, inputs, _ = synthetic(str(DAY))
    public = dict.fromkeys(sources.CBOE,30)
    public.update({"2Y":3.5,"10Y":4.1})
    for name in m.ETFS:
        inputs[name] = inputs["QQQ"]
    result = m.compare((str(d),bars,close,inputs,public) for d in sorted(h.days(DAY))[-30:])
    assert len(h.encode(result))<14000
    assert result["latest"]["signals"]["Yield curve"]=="up"


def test_treasury_year_window(tmp_path):
    with closing(e.ledger(tmp_path)) as db:
        def load(name,start,end):
            assert start.year==2025
            return {("2Y","2025-12-30"):3.5}
        assert e.ingest(db,"Treasury 2025",DAY,1,None,None,load)==("outside window",0)
        assert e.ingest(db,"Treasury 2025",DAY.replace(month=6),1,None,None,load)==("complete",1)


def test_reject_whole_bad_dates_only_in_research():
    from unittest.mock import Mock
    from app.data.providers.schwab import SchwabMarketDataProvider
    from tests.test_schwab_provider import FakeSchwabClient,FakeResponse
    client=FakeSchwabClient()
    provider=SchwabMarketDataProvider(client)
    good=dict(datetime=int(SESSION.market_open.timestamp()*1000),
              open=100,high=101,low=99,close=100,volume=10)
    bad=dict(good,datetime=good["datetime"]-86400000,high=98)
    valid=DAY-timedelta(days=1)
    client.get_price_history_every_day=Mock(return_value=FakeResponse(
        dict(symbol="IWM",empty=False,candles=[bad,good])))
    with pytest.raises(ValueError):
        provider.get_historical_prices("IWM",start_date=valid,end_date=DAY)
    assert len(provider.economic_history("IWM",valid,DAY,intraday=False))==1
    client.get_price_history_every_five_minutes=Mock(return_value=FakeResponse(
        dict(symbol="XLK",empty=False,candles=[bad,dict(good,datetime=bad["datetime"]+300000),good])))
    assert len(provider.economic_history("XLK",valid,DAY,intraday=True))==1
    with pytest.raises(ValueError):
        provider.economic_history("XLK",valid,DAY,intraday=False)


def test_bounded_recovery(tmp_path):
    with closing(e.ledger(tmp_path)) as db:
        with db:
            db.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?)",
                       (str(DAY),"Daily IWM",NOW.timestamp(),"ValidationError",0,1))
        assert e.next_job(db,DAY,NOW.timestamp())=="Daily IWM"
        with db:
            db.execute("UPDATE jobs SET tries=2")
        assert e.next_job(db,DAY,NOW.timestamp())!="Daily IWM"
