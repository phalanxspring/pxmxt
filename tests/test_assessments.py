import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.api.auth import get_current_user
from app.api.dependencies import get_db_session
from app.main import app
from app.schemas.opportunities import OpportunityDiscoveryResponse, SingleDiscoveryResponse
from app.services import assessments
from app.services.history import capture_chain, publish_context
from tests.test_account_research import OWNER, USER
from tests.test_context import bars
from tests.test_discovery_intraday import freeze, intraday_chain
from tests.test_opportunity_api import api_client
from tests.test_single_discovery import AT, OPTIONS, PATH

URL = "/api/v1/research/assessments/demo"


def discover(api_client, monkeypatch, strategy):
    client, provider = api_client
    freeze(monkeypatch, AT)
    provider.get_option_chain.return_value = intraday_chain(AT)
    spread = strategy == "bull_call"
    path = "/api/v1/opportunities/SPY" if spread else PATH
    response = client.get(path, params=dict(OPTIONS, strategies=strategy))
    assert response.status_code == 200, response.text
    schema = OpportunityDiscoveryResponse if spread else SingleDiscoveryResponse
    return schema.model_validate(response.json())


@pytest.mark.parametrize("strategy", ["long_call", "bull_call"])
@pytest.mark.parametrize("reply,status", [
    ('{"highlight":"net_pop"}', "selected"),
    ('{"highlight":"guaranteed"}', "fallback"),
    ('{"highlight":"net_pop","order":true}', "fallback"),
    (TimeoutError(), "fallback"),
])
def test_annotation(api_client, monkeypatch, db_session, strategy, reply, status):
    result = discover(api_client, monkeypatch, strategy)
    capture_chain(db_session, OWNER, intraday_chain(AT), available_at=AT)
    publish_context(db_session, OWNER, "SPY", at=AT, bars=bars())
    select = AsyncMock(return_value=reply)
    if isinstance(reply, Exception):
        select.side_effect = reply
    monkeypatch.setattr(assessments, "_select", select)
    report = asyncio.run(assessments.assess(db_session, OWNER, "demo", result, at=AT, model="test"))
    assert report.regime == "uptrend"
    assert report.status == status and not report.execution_allowed
    assert report.highlight == ("net_pop" if status == "selected" else "maximum_loss")
    assert report.evidence[0].strategy == strategy
    assert report.research_mode and report.portfolio_review == "required"
    assert "guaranteed" not in report.explanation


def test_disabled_and_private(api_client, monkeypatch, db_session):
    from app.api.routes import research
    from datetime import datetime

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return AT.astimezone(tz)

    monkeypatch.setattr(research, "datetime", Clock)
    result = discover(api_client, monkeypatch, "long_put")
    with pytest.raises(ValueError):
        asyncio.run(assessments.assess(db_session, OWNER, "demo", result, at=AT+timedelta(seconds=61)))
    report = asyncio.run(assessments.assess(db_session, OWNER, "demo", result, at=AT))
    assert report.status == "disabled" and report.regime is None
    client, _ = api_client
    monkeypatch.setitem(app.dependency_overrides, get_db_session, lambda: db_session)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: USER)
    assert client.get(URL).json() == report.model_dump(mode="json")
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: dict(USER, sub="bob"))
    assert client.get(URL).status_code == 404


def test_required():
    with TestClient(app) as client:
        for url in (URL, "/api/v1/research/context/SPY", "/api/v1/research/replays/demo"):
            assert client.get(url).status_code == 401


def test_loopback_transport(monkeypatch):
    import httpx

    class Stream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'{"choices":[{"message":{"content":"ok"}}]}'

    def respond(request):
        assert str(request.url) == "http://127.0.0.1:1234/v1/chat/completions"
        assert "authorization" not in request.headers
        assert b"private" not in request.content
        return httpx.Response(200, stream=Stream())

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(
        transport=httpx.MockTransport(respond), **kw))
    evidence = assessments.Evidence(rank=1, strategy="long_put", contracts=("private",),
                                    net_pop=.5, expected_net_pnl=1, maximum_loss=20)
    assert asyncio.run(assessments._select("test", [evidence], None)) == "ok"


def test_unbounded_exclusion(api_client, monkeypatch, db_session):
    monkeypatch.setenv("ALLOW_SHORT_OPTION_RESEARCH", "true")
    result = discover(api_client, monkeypatch, "short_call")
    select = AsyncMock()
    monkeypatch.setattr(assessments, "_select", select)
    report = asyncio.run(assessments.assess(db_session, OWNER, "demo", result, at=AT, model="test"))
    assert report.status == "insufficient_evidence" and not report.evidence
    select.assert_not_called()
