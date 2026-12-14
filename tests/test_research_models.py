import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.analytics.research_models import curve, fill_calibration, fit_slice, realized, weights
from app.main import app
from app.market_calendar import MarketCalendar, get_market_session
from app.services import model_lab as lab
from app.services.qqq_research import errors
from tests.test_qqq_research import AT


def test_slice():
    k=np.linspace(-.1,.1,16)
    iv=np.sqrt(curve(k,[.02,.25,-.45,.01,.07]))
    params,rmse=fit_slice(k,iv,.1)
    assert rmse<.001
    assert fit_slice(k[:6],iv[:6],.1) is None


def test_realized_models():
    prices=100*np.exp(np.cumsum(np.random.default_rng(5).normal(0,.01,90)))
    days=[dict(rv=.0001*(1+.2*np.sin(i)),spot=p) for i,p in enumerate(prices)]
    assert realized(days[:44])["har"] is None
    assert realized(days[:60])["garch"] is None
    estimates=realized(days)
    assert 0<estimates["har"]<1 and 0<estimates["garch"]<1


def test_freeze():
    history=[dict(count=25,errors=[1.,2.,3.]) for _ in range(5)]
    assert weights(history[:4]) is None
    w=weights(history)
    assert sum(w)==pytest.approx(1) and w[0]>w[1]>w[2]
    market=get_market_session(MarketCalendar.NYSE,AT.date())
    first=lab.accumulate({"daily":history},AT,market,100,[])
    assert first["today"]["weights"]==w
    first["at"]=AT.isoformat()
    later=lab.accumulate(first,AT+timedelta(minutes=5),market,102,
                         [dict(bs=100.,crr=0.,midpoint=0.,blend=10.)])
    assert later["today"]["weights"]==w and later["today"]["held"]==1
    assert later["today"]["test"]==[100.,0.,0.,10.]
    assert first["today"]["held"]==0


def test_fills():
    rows=[dict(resolved=i,filled=i%2==0) for i in range(101)]
    assert fill_calibration(rows,98) is None
    out=fill_calibration(rows,99)
    assert out["low"]<out["rate"]==.5<out["high"]


def test_private_focus(monkeypatch):
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","192.168.0.1")
    mock=AsyncMock(side_effect=['{"metric":"pop"}','{"metric":"target"}','{}'])
    monkeypatch.setattr(lab.live_analysis,"_completion",mock)
    data={"study":{"target":None,"scenarios":{"Constant IV":{"pop":.8}}},"secret":"private"}
    assert asyncio.run(lab.focus(data))=="pop"
    assert "private" not in str(mock.await_args)
    assert asyncio.run(lab.focus(data)) is None
    assert asyncio.run(lab.focus(data)) is None


def test_anonymous(tmp_path):
    assert lab.report(tmp_path,1,50,50,False)=={"state":"waiting"}
    with TestClient(app) as client:
        assert client.get("/dashboard/model-lab").status_code==401


def test_owner_route(monkeypatch,tmp_path):
    from app.api.auth import get_current_user
    from app.services import ticket_broker
    from app.services.qqq_research import collector
    monkeypatch.setattr(collector,"root",tmp_path)
    monkeypatch.setitem(app.dependency_overrides,get_current_user,lambda:{"iss":"test","sub":"alice"})
    with TestClient(app) as client:
        path="/dashboard/model-lab"
        monkeypatch.setattr(ticket_broker,"authorized",lambda owner:False)
        assert client.get(path).status_code==403
        monkeypatch.setattr(ticket_broker,"authorized",lambda owner:True)
        assert client.get(path+"?target=0").status_code==422
        assert client.get(path+"?rank=26").status_code==422
        assert client.get(path+"?stop=101").status_code==422
        response=client.get(path)
        assert response.json()=={"state":"waiting"} and "no-store" in response.headers["cache-control"]


def test_holdout_comparison():
    from tests.test_discovery_intraday import intraday_chain
    chain=intraday_chain(AT)
    q=chain.contracts[0]
    name=q.contract.contract_symbol
    mid=(q.bid+q.ask)/2
    prior=dict(at=(AT-timedelta(minutes=5)).isoformat(),
               today=dict(weights=[.25,.25,.5]),
               checks={name:dict(bs=mid-1,crr=mid+1,midpoint=mid)},
               forecasts=[dict(legs=[dict(id=name,multiplier=q.contract.multiplier,
                   expiry=str(q.contract.expiration),time=(AT-timedelta(minutes=5)).isoformat())])])
    assert errors(prior,chain,AT)[0]["blend"]==pytest.approx(0.)
    assert errors(prior,chain,AT+timedelta(minutes=1))==[]


def test_session_boundaries():
    from app.analytics.exit_paths import checkpoints
    end=AT.replace(hour=21)+timedelta(days=7)
    steps=checkpoints(AT,end)
    for years,active in steps:
        at=AT+timedelta(seconds=years*365*86400)
        session=get_market_session(MarketCalendar.NYSE,at.date())
        assert session and session.market_open<=at<=session.market_close
        if active:
            assert at<session.market_close
    assert not steps[-1][1]


def test_late_or_missing_slot():
    market=get_market_session(MarketCalendar.NYSE,AT.date())
    first=market.market_open+timedelta(seconds=15)
    saved=lab.accumulate({},first,market,100,[])
    saved["at"]=first.isoformat()
    assert saved["today"]["complete"]
    assert not lab.accumulate(saved,first+timedelta(minutes=10),market,100,[])["today"]["complete"]
