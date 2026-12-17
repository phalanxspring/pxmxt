from contextlib import closing
from datetime import date,datetime,timedelta,timezone
from unittest.mock import Mock

import pytest

from app.analytics.qqq_history import observations,walk_forward
from app.api.auth import get_current_user
from app.data.market import HistoricalPriceBar
from app.data.providers.schwab import SchwabMarketDataProvider, SchwabDataError
from app.main import app
from app.market_calendar import MarketCalendar,get_market_session
from app.services import qqq_history as h, qqq_research,ticket_broker
from tests.test_hosted import public
from tests.test_schwab_provider import FakeResponse,FakeSchwabClient

DAY=date(2026,12,16)
SESSION=get_market_session(MarketCalendar.NYSE,DAY)


def series(s):
    return [HistoricalPriceBar(timestamp=s.market_open+timedelta(minutes=i*5),
            open=600,high=601,low=599,close=600,volume=50)
            for i in range(int((s.market_close-s.market_open).total_seconds()/300))]


def test_session_gate_and_short_day():
    assert h.target(SESSION.market_open) is None
    assert h.target(SESSION.market_close+timedelta(minutes=29)) is None
    assert h.target(SESSION.market_close+timedelta(minutes=31))==DAY
    short=get_market_session(MarketCalendar.NYSE,date(2026,11,27))
    bars=series(short)
    assert len(bars)==42
    assert h.normalize(short,bars,bars[-1],True)[0]=="complete"
    assert h.normalize(short,bars[:-1],bars[-1],True)[1] is None
    assert h.normalize(short,bars,None,True)[1] is None
    assert h.normalize(short,bars,None,False)[0]=="complete"
    assert h.normalize(short,bars[1:]+bars[1:2],None,False)[1] is None


def test_five_minute_provider():
    c=FakeSchwabClient()
    p=SchwabMarketDataProvider(c)
    candles=[dict(datetime=int(x.timestamp.timestamp()*1000),open=600,high=601,low=599,
                  close=600,volume=5) for x in series(SESSION)]
    c.get_price_history_every_five_minutes=Mock(return_value=FakeResponse(
        dict(symbol="QQQ",candles=candles,empty=False)))
    assert len(p.research_five_minutes("QQQ",DAY,DAY))==78
    assert c.get_price_history_every_five_minutes.call_args.kwargs["need_extended_hours_data"] is False
    with pytest.raises(ValueError):
        p.research_five_minutes("XYZ",DAY,DAY)
    candles.append(candles[0])
    with pytest.raises(SchwabDataError):
        p.research_five_minutes("QQQ",DAY,DAY)


def test_boundaries_and_retry(tmp_path):
    s={DAY:SESSION}
    bars=series(SESSION)
    with closing(h.ledger(tmp_path)) as db:
        h.download(db,"QQQ",s,100,lambda *args:(bars,[bars[-1]]))
        for ticker in h.SYMBOLS[1:]:
            h.download(db,ticker,s,100,lambda *args:([],[]))
        assert h.next_window(db,s,150) is None
        assert h.next_window(db,s,3700)[0]!="QQQ"
        assert db.execute("SELECT count(*) FROM sessions").fetchone()==(1,)
    with closing(h.ledger(tmp_path)) as db:
        assert h.next_window(db,s,150) is None


def test_forecasts_unchanged_by_future():
    bars=[x.model_dump() for x in series(SESSION)]
    a=next(observations(bars,600))
    changed=bars[:-1]+[dict(bars[-1],high=620,close=620)]
    b=next(observations(changed,620))
    assert a["safe"] and not b["safe"] and b["touched"]
    assert a["window"]=="10:00" and a["baseline"]==b["baseline"]
    assert a["strike"]==b["strike"] and a["trend"]==b["trend"]


def test_peer_overlap_and_prior_only():
    bars=[x.model_dump() for x in series(SESSION)]
    days=[(str(date(2026,11,1)+timedelta(days=i)),bars,600) for i in range(21)]
    d=days[-1][0]
    peers={d:{"SPY":bars,"TLT":bars[1:]}}
    a=walk_forward(days,peers)
    b=walk_forward(days[:-1]+[(d,bars,610)],peers)
    assert a["evaluated"]["days"]==1
    assert a["evaluated"]["predicted"]==b["evaluated"]["predicted"]
    assert a["selected"]["predicted"]==b["selected"]["predicted"]
    assert a["evaluated"]["safe"]>b["evaluated"]["safe"]
    assert len(b["peers"])==1 and b["peers"][0]["name"]=="SPY"
    assert b["cases"][0]["prior_failures"]==0
    with pytest.raises(ValueError):
        walk_forward(days[::-1])


def test_access(public,tmp_path,monkeypatch):
    path="/dashboard/qqq-history"
    monkeypatch.setattr(qqq_research.collector,"root",tmp_path)
    assert public.get(path).status_code==401
    monkeypatch.setitem(app.dependency_overrides,get_current_user,lambda:{"iss":"test","sub":"owner"})
    monkeypatch.setattr(ticket_broker,"authorized",lambda _:False)
    assert public.get(path).status_code==403
    monkeypatch.setattr(ticket_broker,"authorized",lambda _:True)
    assert public.get(path).json()==dict(execution_allowed=False,report=None)
    assert public.post(path,json={}).status_code==405


def test_chain_import_and_missing_exit(tmp_path):
    import json
    from tests.test_decision_desk import sample
    from app.services.history_options import import_jsonl, replay_day
    p=tmp_path/"archive.jsonl"
    raw=sample()
    raw["chain"]["underlying_observations"]=[]
    p.write_text(json.dumps(raw))
    assert replay_day(import_jsonl(p))["skipped"]=={"missing_chain":3}
    p.write_text(json.dumps(raw)+"\n"+json.dumps(raw))
    with pytest.raises(ValueError):
        list(import_jsonl(p))
    raw["chain"]["as_of"]="2026-12-15T19:00:00Z"
    p.write_text(json.dumps(raw))
    with pytest.raises(ValueError):
        list(import_jsonl(p))
