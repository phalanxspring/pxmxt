import asyncio
import json
import time
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from app.api.auth import get_current_user
from app.api.routes import live
from app.main import app
from tests.test_discovery_intraday import freeze, intraday_chain
from tests.test_opportunity_api import api_client
from tests.test_single_discovery import AT, OPTIONS

ROOT = "/api/v1/opportunities/live/"


def events(response):
    assert response.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_requires_auth():
    with TestClient(app) as client:
        for path in ("SPY", "standalone/SPY", "all/SPY"):
            assert client.get(ROOT+path).status_code == 401


@pytest.fixture
def desk(api_client, monkeypatch):
    freeze(monkeypatch, AT)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: {"exp":time.time()+60})
    monkeypatch.setattr(live, "INTERVAL", 0)
    monkeypatch.setattr(live, "BATCH", 2)
    client, provider = api_client
    provider.get_option_chain.return_value = intraday_chain(AT)
    return client, provider


@pytest.mark.parametrize("path,strategy", [("SPY","bull_put"),("standalone/SPY","long_put")])
def test_refresh(desk, path, strategy):
    client, provider = desk
    args = dict(OPTIONS, strategies=strategy)
    response = client.get(ROOT+path,params=args)
    first, second, end = events(response)
    assert first["snapshot"] == second["snapshot"]
    assert first["snapshot"]["opportunities"]
    assert end == {"status":204}
    assert provider.get_option_chain.call_count == 2
    assert first["snapshot"] == client.get("/api/v1/opportunities/"+path,params=args).json()


def test_failure_stops_stream(desk):
    client, provider = desk
    chain = intraday_chain(AT)
    provider.get_option_chain.side_effect = [chain,chain.model_copy(update={"underlying_observations":()})]
    first, error = events(client.get(ROOT+"SPY",params=OPTIONS))
    assert first["status"] == 200 and error["status"] == 503
    assert error["detail"]["code"] == "market_data_quality_rejected"
    assert "snapshot" not in error


def test_invalid_or_expired(desk, monkeypatch):
    client, provider = desk
    assert client.get(ROOT+"SPY?min_dte=8&max_dte=1").status_code == 422
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: {"exp":time.time()-1})
    assert client.get(ROOT+"SPY").status_code == 401
    provider.get_option_chain.assert_not_called()


def test_disconnect_and_expiry():
    async def run():
        request = AsyncMock()
        request.is_disconnected.return_value = True
        scan = Mock()
        assert not [x async for x in live._events(request,time.time()+10,scan,"SPY",None,None)]
        request.is_disconnected.return_value = False
        assert [x async for x in live._events(request,0,scan,"SPY",None,None)] == [live._event({"status":401})]
        scan.assert_not_called()
    asyncio.run(run())


def test_capacity_released(desk,monkeypatch):
    from threading import BoundedSemaphore
    client, provider = desk
    limiter = BoundedSemaphore(1)
    monkeypatch.setattr(live,"_slots",limiter)
    with limiter:
        assert events(client.get(ROOT+"SPY",params=OPTIONS)) == [{"status":429}]
    provider.get_option_chain.assert_not_called()
    snapshots = events(client.get(ROOT+"SPY",params=dict(OPTIONS,max_quote_age_seconds=4)))
    assert snapshots[0]["valid_for"] == 4
    assert limiter.acquire(blocking=False)


def test_token_expires_during_refresh(desk,monkeypatch):
    client, provider = desk
    monkeypatch.setitem(app.dependency_overrides,get_current_user,lambda: {"exp": 300})
    monkeypatch.setattr(live,"time",Mock(time=Mock(side_effect=[100,101,301])))
    assert events(client.get(ROOT+"SPY",params=OPTIONS)) == [{"status":401}]
    assert provider.get_option_chain.call_count == 1


def reviewed(desk, monkeypatch, path, strategy, response, age=0):
    from app.services import live_analysis
    monkeypatch.setenv("DASHBOARD_QWEN_HOST", "192.168.0.1")
    monkeypatch.setattr(live, "time", Mock(time=lambda: AT.timestamp()+age))
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: {"exp":AT.timestamp()+60})
    model = AsyncMock(return_value=response)
    monkeypatch.setattr(live_analysis, "_completion", model)
    frames = events(desk[0].get(ROOT+path, params=dict(OPTIONS, strategies=strategy),
                                headers={"X-Discovery-Analysis":"qwen"}))
    return frames, model


@pytest.mark.parametrize("path,strategy", [("SPY","bull_put"),("standalone/SPY","long_put")])
def test_review(desk, monkeypatch, path, strategy):
    frames, model = reviewed(desk, monkeypatch, path, strategy, '{"focus":"net_pop","preferred_rank":1,"compare_rank":2}')
    first, a, second, b, end = frames
    assert first["snapshot_id"] == a["snapshot_id"] != second["snapshot_id"] == b["snapshot_id"]
    assert a["analysis"]["source"] == "qwen" and a["analysis"]["previous"] is None
    assert "inputs" not in a["analysis"]
    assert b["analysis"]["previous"]["rank"] == 1 and end["status"] == 204
    prompt = model.await_args.args[1]["messages"][1]["content"]
    assert "SPY" not in prompt and "contracts" not in prompt
    assert len(json.loads(prompt)) == min(25, len(first["snapshot"]["opportunities"]))


@pytest.mark.parametrize("response", ['{"focus":"net_pop","preferred_rank":1,"compare_rank":99}', 'bad',
                                      '{"focus":"net_pop","preferred_rank":1,"compare_rank":2,"order":true}'])
def test_review_fallback(desk, monkeypatch, response):
    frames, _ = reviewed(desk, monkeypatch, "SPY", "bull_put", response)
    assert frames[1]["analysis"]["source"] == "rules"
    assert frames[2]["snapshot"] == frames[0]["snapshot"]


def test_review_expired(desk, monkeypatch):
    frames, model = reviewed(desk, monkeypatch, "SPY", "bull_put", "", 30)
    assert not frames[0]["analyzing"]
    model.assert_not_awaited()


@pytest.mark.parametrize("path,strategy", [("SPY","bull_put"),("standalone/SPY","long_put")])
@pytest.mark.parametrize("days,hours", [(2,0),(3,-2),(3,0)])
def test_session_preview(desk, monkeypatch, path, strategy, days, hours):
    from datetime import timedelta
    client, provider = desk
    at = AT + timedelta(days=days, hours=hours)
    from app.services import live_analysis
    freeze(monkeypatch, at)
    monkeypatch.setattr(live, "time", Mock(time=lambda: at.timestamp()))
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: {"exp":at.timestamp()+60})
    monkeypatch.setenv("DASHBOARD_QWEN_HOST", "192.168.0.1")
    model = AsyncMock(return_value='{"focus":"net_pop","preferred_rank":1,"compare_rank":2}')
    monkeypatch.setattr(live_analysis, "_completion", model)
    provider.get_option_chain.return_value = intraday_chain(AT, 3)
    args = dict(OPTIONS, strategies=strategy, max_dte=7)
    frames = events(client.get(ROOT+path, params=args, headers={
        "X-Session-Preview":"include", "X-Discovery-Analysis":"qwen"}))
    first = frames[0]
    assert first["status"] == 200, first
    assert first["snapshot"]["opportunities"]
    preview = first["session_preview"]
    assert preview["quotes"][0]["at"] == AT.isoformat()
    assert preview["quotes"][0]["expiration"] == "2026-12-14"
    assert first["analyzing"] and first["snapshot_id"] == frames[1]["snapshot_id"]
    assert frames[1]["analysis"]["source"] == "qwen"
    assert "stale" in model.await_args.args[1]["messages"][0]["content"]
    assert frames[-1]["status"] == 204
    if days == 3 and not hours:
        assert preview["next_open"] is None
    else:
        assert preview["next_open"].startswith("2026-12-14T14:30")
        assert provider.get_option_chain.call_count == 1
    model.reset_mock()
    plain = events(client.get(ROOT+path, params=args, headers={"X-Session-Preview":"include"}))
    assert "session_preview" in plain[0] and "analyzing" not in plain[0]
    model.assert_not_awaited()
    assert events(client.get(ROOT+path,params=args))[0]["status"] == 503


def test_preview_preserves_current_ranking(desk):
    from datetime import timedelta
    client, provider = desk
    chain = intraday_chain(AT)
    chain.contracts[0] = chain.contracts[0].model_copy(update={"quote_timestamp": AT-timedelta(minutes=5)})
    provider.get_option_chain.return_value = chain
    args = dict(OPTIONS, strategies="bull_put")
    regular = events(client.get(ROOT+"SPY",params=args))[0]
    frame = events(client.get(ROOT+"SPY",params=args,headers={"X-Session-Preview":"include"}))[0]
    assert frame["snapshot"] == regular["snapshot"] and "session_preview" not in frame
    assert len(frame["older_quotes"]) == 1


def test_preview_rejects_older_session(desk, monkeypatch):
    from datetime import timedelta
    freeze(monkeypatch, AT+timedelta(days=4))
    client, provider = desk
    provider.get_option_chain.return_value = intraday_chain(AT,7)
    frame = events(client.get(ROOT+"SPY", params=dict(OPTIONS,max_dte=7),
                              headers={"X-Session-Preview":"include"}))[0]
    assert frame["status"] == 503


@pytest.mark.parametrize("short", [True, False])
def test_combined(desk, monkeypatch, short):
    client, provider = desk
    monkeypatch.setenv("ALLOW_SHORT_OPTION_RESEARCH", str(short).lower())
    response = client.get("/api/v1/opportunities/all/SPY", params=OPTIONS)
    assert response.status_code == 200, response.text[:200]
    body = response.json()
    assert ("short_put" in body["scanned_strategies"]) is short
    assert len(body["scanned_strategies"]) == (8 if short else 6)
    assert provider.get_option_chain.call_count == 1
    rows = [row.get("opportunity",row) for row in body["opportunities"]]
    assert {"bull_put","long_put"} <= {leg["strategy"] for leg in rows}
    assert all(leg["strategy"] != "short_call" for leg in rows)
    pops = [leg["net_probability_of_profit"] for leg in rows]
    assert pops == sorted(pops,reverse=True)
    assert events(client.get(ROOT+"all/SPY", params=OPTIONS))[0]["snapshot"] == body
    assert provider.get_option_chain.call_count == 3
    assert client.get(ROOT+"all/SPY?max_dte=61").status_code == 422


def test_all_stale_review(desk, monkeypatch):
    from datetime import timedelta
    from app.services import live_analysis
    client, provider = desk
    at = AT+timedelta(days=2)
    freeze(monkeypatch, at)
    monkeypatch.setattr(live, "time", Mock(time=lambda: at.timestamp()))
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: {"exp":at.timestamp()+60})
    monkeypatch.setenv("DASHBOARD_QWEN_HOST", "192.168.0.1")
    model = AsyncMock(return_value='{"focus":"net_pop","preferred_rank":1,"compare_rank":2}')
    monkeypatch.setattr(live_analysis, "_completion", model)
    provider.get_option_chain.return_value = intraday_chain(AT, 3)
    frame, review, end = events(client.get(ROOT+"all/SPY", params=dict(OPTIONS,max_dte=7),
        headers={"X-Session-Preview":"include", "X-Discovery-Analysis":"qwen"}))
    assert frame["session_preview"]["quotes"] and frame["snapshot_id"] == review["snapshot_id"]
    assert review["analysis"]["source"] == "qwen" and end["status"] == 204
    provider.get_option_chain.assert_called_once()
    assert provider.get_option_chain.call_args.kwargs.get("option_type") is None


def test_full_qwen_review(monkeypatch):
    from app.services import live_analysis as analysis
    from types import SimpleNamespace
    monkeypatch.setenv("DASHBOARD_QWEN_HOST", "192.168.0.1")
    model = AsyncMock(return_value='{"focus":"maximum_loss","preferred_rank":25,"compare_rank":12}')
    monkeypatch.setattr(analysis, "_completion", model)
    result = SimpleNamespace(opportunities=[
        SimpleNamespace(strategy="long_call",contract_symbol=f"PRIVATE{i}",
                        net_probability_of_profit=.8-i*.01,expected_net_pnl=i,maximum_loss=500-i)
        for i in range(30)])
    rows = analysis.evidence(result)
    review = asyncio.run(analysis.analyze(rows, rows, stale=True))
    assert review["count"] == 25 and review["ranks"] == [25,12]
    assert review["source"] == "qwen" and review["focus"] == "maximum_loss"
    prompt = model.await_args.args[1]["messages"][1]["content"]
    assert "PRIVATE" not in prompt
    assert json.loads(prompt) == analysis.model_inputs(rows, {(r.strategy,r.contracts): r for r in rows}, None)
    assert [r[0] for r in json.loads(prompt)] == list(range(1,26))
    for a,b in [(25,25),(26,1),(1,26),(0,1)]:
        model.return_value = json.dumps(dict(focus="net_pop",preferred_rank=a,compare_rank=b))
        with pytest.raises(ValueError):
            asyncio.run(analysis.analyze(rows, ()))


def test_cushion_prompt(monkeypatch):
    from types import SimpleNamespace
    from datetime import timedelta
    from app.services import spread_review, live_analysis
    from app.services.assessments import Evidence
    monkeypatch.setenv("DASHBOARD_QWEN_HOST", "192.168.0.1")
    model = AsyncMock(return_value='{"focus":"maximum_loss","preferred_rank":1,"compare_rank":1,"notes":["PL"],"emphasis":"none"}')
    monkeypatch.setattr(live_analysis, "_completion", model)
    row = Evidence(rank=1, strategy="bear_call", contracts=("PRIVATE1","PRIVATE2"),
                   net_pop=.8, expected_net_pnl=5., maximum_loss=100.)
    details = [dict(legs=[dict(side=1,strike=102),dict(side=-1,strike=101)])]
    args = details, [row], (AT,101.25)
    assert spread_review.cushions(*args, None) == [[1,-.25,None,None]]
    assert spread_review.cushions(*args,(AT-timedelta(seconds=70),99)) == [[1,-.25,None,None]]
    checks = spread_review.cushions(*args,(AT-timedelta(seconds=8),100))
    assert checks == [[1,-.25,1.25,8]]
    assert not spread_review.cushions(details,[SimpleNamespace(strategy="bull_put")],(AT,101),None)
    context = dict(cushions=checks,legs=[[0,1,-2]],headlines=[])
    review = asyncio.run(live_analysis.analyze([row], (), context=context))
    assert review["cushions"] == checks
    prompt = str(model.call_args.args[1]["messages"])
    assert "upward erosion" in prompt and "PRIVATE" not in prompt

@pytest.mark.parametrize("paired", [True, False])
def test_inspector_only_shows_confirmed_inputs_to_owner(desk, monkeypatch, paired):
    from app.services import live_analysis
    monkeypatch.setenv("DASHBOARD_QWEN_HOST", "192.168.0.1")
    monkeypatch.setattr(live, "time", Mock(time=lambda: AT.timestamp()))
    monkeypatch.setattr(live, "owner_key", lambda user: "test")
    monkeypatch.setattr(live.ticket_broker, "authorized", lambda key: paired)
    monkeypatch.setattr(live.ticket_broker, "register", lambda *args: [])
    model = AsyncMock(return_value='{"focus":"net_pop","preferred_rank":1,"compare_rank":2}')
    monkeypatch.setattr(live_analysis, "_completion", model)
    frames = events(desk[0].get(ROOT+"SPY",params=dict(OPTIONS,strategies="bull_put"),
        headers={"X-Discovery-Analysis":"qwen","X-Discovery-Details":"include","X-Ticket-Details":"include"}))
    review = frames[3]["analysis"]
    assert review["source"]=="qwen"
    if paired:
        assert review["inputs"] == json.loads(model.await_args.args[1]["messages"][1]["content"])
    else:
        assert "inputs" not in review
