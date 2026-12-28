import gzip
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.api import dependencies
from app.main import app
from app.services import qqq_research as research
from tests.test_discovery_intraday import freeze
from tests.test_opportunity_api import make_chain, valid_underlying_observations

AT = datetime(2026,12,14,15,0,16,tzinfo=timezone.utc)


@pytest.fixture
def worker(tmp_path,monkeypatch):
    monkeypatch.setattr(research,"RESERVE",0)
    (tmp_path/"enabled").touch()
    return research.Collector(tmp_path)


def test_disabled_closed_and_storage(worker,monkeypatch):
    read = Mock()
    for at in [AT.replace(hour=14), AT.replace(hour=21), AT.replace(day=13),
               AT.replace(day=25), AT.replace(month=11,day=27,hour=19)]:
        worker.tick(at,read)
        assert worker.report["state"]=="waiting for open"
    monkeypatch.setattr(research,"RESERVE",10**18)
    worker.tick(AT,read)
    assert worker.report["state"]=="storage paused"
    (worker.root/"enabled").unlink()
    worker.tick(AT,read)
    assert worker.report["state"]=="disabled"
    read.assert_not_called()


def test_discovery_capture_restart_and_marks(worker,monkeypatch):
    provider = Mock()
    monkeypatch.setattr(dependencies,"create_opportunity_discovery_service",
                        lambda:research.OpportunityDiscoveryService(provider))
    for i in range(2):
        at = AT+timedelta(minutes=5*i)
        freeze(monkeypatch,at)
        chain = make_chain("QQQ")
        provider.get_option_chain.return_value = chain.model_copy(update={
            "as_of":at,"underlying_observations":valid_underlying_observations("QQQ",100.,at),
            "contracts":[q.model_copy(update={"quote_timestamp":at,
                "contract":q.contract.model_copy(update={"expiration":at.date()+timedelta(days=4)})})
                for q in chain.contracts]})
        worker.tick(at)
        assert worker.report["last"][1]=="saved",worker.report
        worker = research.Collector(worker.root)
        worker.tick(at+timedelta(seconds=4))
        assert provider.get_option_chain.call_count==i+1
        provider.get_option_chain.assert_called_with("QQQ",from_date=at.date(),
            to_date=at.date()+timedelta(days=60),option_type=None,strike_count=16)
    assert worker.report["matched"]>0
    assert worker.report["scores"][0]>0 and worker.report["scores"][3]==0
    with sqlite3.connect(worker.root/"samples.sqlite") as db:
        raw=db.execute("SELECT payload FROM samples ORDER BY slot DESC LIMIT 1").fetchone()[0]
    result=json.loads(gzip.decompress(raw))
    assert result["marks"][0]["midpoint_pnl"]<0
    assert result["original"]==len(result["chain"]["contracts"])==6
    assert any(result["checks"].values())
    from app.services.model_lab import report
    lab=report(worker.root,1,50,50,False)
    assert lab["study"]["paths"]==10000
    assert lab["prices"] and lab["prices"][0]["blend"] is None
    pinned=report(worker.root,1,25,50,True,lab["slot"]-1)
    assert pinned["slot"]!=lab["slot"] and pinned["study"]["event"]
    assert report(worker.root,1,25,50,False,lab["slot"]+1)=={"state":"waiting"}
    assert len(lab["study"]["scenarios"])==4
    for row in lab["study"]["scenarios"].values():
        assert 0<=row["pop"]<=1 and 0<=row["stop"]+(row["target"] or 0)<=1
    assert lab["history"]["held"]==0
    freeze(monkeypatch,at+timedelta(minutes=5))
    worker.tick(at+timedelta(minutes=5))
    assert worker.report["saved"]==2 and worker.report["attempts"]==3


def test_unavailable(worker):
    worker.tick(AT,Mock(side_effect=RuntimeError("private")))
    assert worker.report["saved"]==0 and "private" not in str(worker.report)
    with TestClient(app) as client:
        assert client.get("/dashboard/collector").status_code==401


def test_tree():
    from app.analytics.american import american_price
    from app.analytics.pricing import black_scholes
    inputs = (100,100,1,.2,.05)
    assert american_price("call",*inputs,steps=512)==pytest.approx(
        black_scholes("call",*inputs).price,abs=.005)
    assert american_price("put",*inputs)>black_scholes("put",*inputs).price
    assert american_price("put",1,100,1,.2,.05)>=99
    with pytest.raises(ValueError):
        american_price("call",100,100,1,.001,1)


def upstream_failure(status):
    import httpx
    from fastapi import HTTPException
    from app.data.services.market_data import MarketDataServiceError
    from app.data.providers.schwab import SchwabDataError
    cause=httpx.HTTPStatusError("sensitive",request=httpx.Request("GET","https://invalid.invalid"),
                                response=httpx.Response(status))
    broker=SchwabDataError("private")
    broker.__cause__=cause
    service=MarketDataServiceError("private")
    service.__cause__=broker
    api=HTTPException(502)
    api.__cause__=service
    return api


@pytest.mark.parametrize("code",[400,401,403,404,429])
def test_no_retry_for_permanent_failure(worker,code):
    read=Mock(side_effect=upstream_failure(code))
    worker.tick(AT,read)
    assert read.call_count==1 and worker.report["last"][1]==f"scan rejected 502 · upstream HTTP {code}"


def test_transient_qqq_retry(worker,monkeypatch):
    from types import SimpleNamespace
    sleep=Mock()
    monkeypatch.setattr(research,"time",SimpleNamespace(time=AT.timestamp,sleep=sleep))
    market=research.get_market_session(research.MarketCalendar.NYSE,AT.date())
    extra={"partial":1}
    read=Mock(side_effect=[upstream_failure(503),"fresh"])
    assert research.read_slot(worker.root,int(AT.timestamp())//300,market,read,extra)==("fresh","upstream HTTP 503")
    assert extra=={} and read.call_count==2
    sleep.assert_called_once_with(2)
    read=Mock(side_effect=upstream_failure(502))
    worker.tick(AT,read)
    worker.tick(AT,read)
    assert read.call_count==2 and worker.report["saved"]==0
    assert "private" not in str(worker.report)


def test_no_retry_for_late_or_unclassified_qqq(worker,monkeypatch):
    from types import SimpleNamespace
    from fastapi import HTTPException
    monkeypatch.setattr(research,"time",SimpleNamespace(time=lambda:AT.timestamp()+58))
    read=Mock(side_effect=upstream_failure(502))
    worker.tick(AT,read)
    assert read.call_count==1
    assert research.upstream(HTTPException(502))[1] is None


def test_qqq_sanitized_nonretry_categories():
    import json
    import httpx
    from fastapi import HTTPException
    from app.data.providers.schwab import SchwabDataError
    for cause, category in (
        (httpx.RemoteProtocolError("private"), "upstream transport error"),
        (json.JSONDecodeError("private","payload",0), "invalid market data JSON"),
        (ValueError("private"), "market data validation error"),
        (SchwabDataError("private"), "Schwab provider error"),
    ):
        error=HTTPException(502)
        error.__cause__=RuntimeError("wrapper")
        error.__cause__.__cause__=cause
        assert research.upstream(error)==(category,None)


def test_alternate_oauth_transport():
    import pytest
    from fastapi import HTTPException
    transport=pytest.importorskip("httpx2")
    for code,delay in [(503,2),(502,2),(429,None),(403,None),(400,None)]:
        response=transport.Response(code,request=transport.Request("GET","https://example.invalid/private"))
        with pytest.raises(transport.HTTPStatusError) as caught:
            response.raise_for_status()
        error=HTTPException(502)
        error.__cause__=RuntimeError()
        error.__cause__.__cause__=caught.value
        assert research.upstream(error)==(f"upstream HTTP {code}",delay)
