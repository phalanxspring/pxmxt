import asyncio
from contextlib import closing
from datetime import timedelta
import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import numpy as np
import pytest

from app.api.auth import get_current_user
from app.main import app
from app.services import strike_desk as desk, ticket_broker, qqq_research
from app.analytics import strike_forecast as model
from app.market_calendar import get_market_session, MarketCalendar
from tests.test_hosted import public
from tests.test_qqq_research import AT

SESSION = get_market_session(MarketCalendar.NYSE,AT.date())


def sample(at=AT):
    quotes = [dict(contract=dict(underlying_symbol="QQQ",multiplier=100,strike=k,
        expiration=at.date().isoformat()),quote_timestamp=at.isoformat(),volume=k,
        implied_volatility=.22,bid_size=8,ask_size=2,open_interest=100,bid=1,ask=1.1)
        for k in [499,500,501]]
    return dict(at=at.isoformat(),spot_time=at.isoformat(),chain=dict(
        underlying_symbol="QQQ",underlying_price=500,contracts=quotes))


def test_probabilities_and_strict_tie():
    f = model.features(sample(),SESSION)
    p = model.predict([f],[],1)
    assert p == model.predict([f],[],1)
    a,b,c = p["grid"]
    assert a["below"]<b["below"]==.5<c["below"]
    assert a["above"]+a["below"]==1 and b["touch"]==1
    assert a["touch"]==pytest.approx(2*a["below"],abs=.03)
    assert c["touch"]==pytest.approx(2*c["above"],abs=.03)
    assert model.score(dict(**f,**p),500)["bins"][1]==(.5,0)
    assert p["bands"]["95"][0]<p["bands"]["80"][0]<500
    assert f["pressure"]==.6 and f["volume_peak"]==501
    assert not p["learned"]


def test_invalid_or_missing_inputs():
    data = sample()
    for q in data["chain"]["contracts"]:
        q["implied_volatility"] = None
    f = model.features(data,SESSION)
    assert model.predict([f],[],0) is None
    data["spot_time"] = (AT-timedelta(seconds=95)).isoformat()
    with pytest.raises(ValueError):
        model.features(data,SESSION)
    data = sample()
    data["chain"]["underlying_symbol"] = "SPY"
    with pytest.raises(ValueError):
        model.features(data,SESSION)


def test_adjacent_only_volume_and_prior():
    f = model.features(sample(),SESSION)
    rows = [dict(f,iv=None,spot=500+i,at=f["at"]+300*i,volume=i*10) for i in range(7)]
    p = model.predict(rows,[],0)
    assert p["realized"]>0 and p["vwap"]==503 and p["implied"] is None
    assert model.predict(rows[:-2]+rows[-1:],[],0) is None
    x = np.ones(6)
    assert model.fit([("one",x,1)]*80,x) is None
    assert 0<model.fit([(str(i),x,1) for i in range(20)],x)<1


def test_prospective_scoring(tmp_path,monkeypatch):
    (tmp_path/"enabled").touch()
    slot = int(AT.timestamp())//300
    with closing(sqlite3.connect(tmp_path/"samples.sqlite")) as source,source:
        source.execute("CREATE TABLE samples(slot INTEGER PRIMARY KEY,payload BLOB)")
        source.execute("INSERT INTO samples VALUES(?,?)",(slot,qqq_research.encode(sample())))
    now = AT+timedelta(seconds=40)
    with closing(desk.ledger(tmp_path)) as db:
        key,f = desk.capture(db,tmp_path,now)
        assert key==slot and not desk.capture(db,tmp_path,now)
        assert desk.report(tmp_path,now)["current"]
        assert not desk.report(tmp_path,now+timedelta(minutes=8))["current"]
        lookup = Mock(return_value=[SimpleNamespace(timestamp=AT,low=497,high=504,close=502,volume=200)])
        desk.settle(db,SESSION.market_close,lookup)
        lookup.assert_not_called()
        after = SESSION.market_close+timedelta(minutes=21)
        desk.settle(db,after,lookup)
        desk.settle(db,after,lookup)
        lookup.assert_called_once_with(AT.date(),AT.date())
        result = desk.report(tmp_path,after,True)
        assert result["scores"]["days"]==1 and result["scores"]["error"]==2
        assert not list(desk.training_set(db,f["day"],after.timestamp()+1))
        assert not list(desk.training_set(db,"2026-12-15",now.timestamp()))
        assert len(list(desk.training_set(db,"2026-12-15",after.timestamp()+1)))==1
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","192.168.0.1")
    fake = AsyncMock(return_value=json.dumps(dict(bias="mixed",support="gamma",challenge="pressure")))
    monkeypatch.setattr(desk.ai.live_analysis,"_completion",fake)
    review = asyncio.run(desk.comment(f))
    assert fake.call_args.args[1]["model"]=="qwen/qwen3-14b"
    desk.record_review(tmp_path,slot,review,now.timestamp())
    assert desk.report(tmp_path,now)["latest"]["grid"]==f["grid"]
    fake.return_value='{"bias":"buy","support":"pressure","challenge":"gamma"}'
    with pytest.raises(ValueError):
        asyncio.run(desk.comment(f))


def test_early_close_and_missing_bar(tmp_path):
    now = AT.replace(month=11,day=27,hour=18)
    with closing(desk.ledger(tmp_path)) as db,db:
        db.execute("INSERT INTO predictions VALUES(1,'2026-11-27',0,'{}',NULL,NULL)")
        lookup = Mock(return_value=[])
        for minutes in [0,19,20,30,81,150]:
            desk.settle(db,now+timedelta(minutes=minutes),lookup)
        assert lookup.call_count==2
        assert not db.execute("SELECT * FROM closes").fetchall()


def test_only_owner(public,monkeypatch,tmp_path):
    path="/dashboard/strike-forecast"
    monkeypatch.setattr(qqq_research.collector,"root",tmp_path)
    assert public.get(path).status_code==401
    monkeypatch.setitem(app.dependency_overrides,get_current_user,lambda:{"iss":"test","sub":"owner"})
    monkeypatch.setattr(ticket_broker,"authorized",lambda x:False)
    assert public.get(path).status_code==403
    monkeypatch.setattr(ticket_broker,"authorized",lambda x:True)
    assert "no-store" in public.get(path).headers["cache-control"]
    assert public.get(path+"?full=true").json()["latest"] is None
    assert public.post(path,json={}).status_code==405


def test_walk_forward_weights_and_calibration(tmp_path):
    f = model.features(sample(),SESSION)
    rows = [dict(f,spot=500+.05*i,at=f["at"]+300*i) for i in range(7)]
    with closing(desk.ledger(tmp_path)) as db,db:
        for i in range(21):
            day = (AT.date()-timedelta(days=31-i)).isoformat()
            body = dict(**rows[-1],**model.predict(rows,[],i))
            db.execute("INSERT INTO predictions VALUES(?,?,?,?,NULL,NULL)",(i,day,1,json.dumps(body)))
            db.execute("INSERT INTO closes VALUES(?,?,?)",(day,501,2))
        trained = model.predict(rows,list(desk.training_set(db,f["day"],3)),100)
        assert trained["learned"] and 0<trained["iv_weight"]<1
        assert trained["iv_weight"]!=.5
        scores = desk.evaluate(db)
        assert scores["days"]==21 and sum(b[0] for b in scores["calibration"])==63


def test_peer_alignment_and_news(tmp_path):
    from app.services import operations
    now = AT.timestamp()
    with closing(operations.connect(tmp_path)) as db,db:
        for i in [0,1]:
            body = {name:[100+i,now-300+300*i] for name in ("SPY","SMH")}
            db.execute("INSERT INTO frames VALUES(?,?)",(i,json.dumps(body)))
    assert desk.peers(tmp_path,1,now)==pytest.approx(np.log(1.01))
    assert desk.peers(tmp_path,1,now+200) is None
    with closing(desk.ai.ledger(tmp_path)) as db,db:
        db.execute("INSERT INTO reports(id,kind,slot,created,body) VALUES('a','review',1,?,?)",
                   (now,json.dumps(dict(headlines=[dict(title="event")]))))
    assert desk.headlines(tmp_path,now)==["event"]
    assert not desk.headlines(tmp_path,now-1)
