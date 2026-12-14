from datetime import timedelta

from app.api.auth import get_current_user
from app.api.dependencies import get_db_session
from app.main import app
from app.services.assessments import Evidence
from app.services.research_log import sample
from tests.test_account_research import OWNER, USER, T
from tests.test_opportunity_api import api_client
from tests.test_live_discovery import desk

URL = "/api/v1/research/samples/SPY?start=2025-12-01&end=2025-12-01"


def test_sample_history(api_client, db_session, monkeypatch):
    client, _ = api_client
    monkeypatch.setitem(app.dependency_overrides, get_db_session, lambda: db_session)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: USER)
    rows = [Evidence(rank=i, contracts=[str(i)], strategy="long_put", net_pop=.9-i*.1,
                     expected_net_pnl=2, maximum_loss=100) for i in (1, 2)]
    for seconds, stale, source in [(0, False, "qwen"), (20, False, "qwen"),
                                   (300, True, "qwen"), (330, False, "rules")]:
        at = T + timedelta(seconds=seconds)
        details = [dict(expiry="2025-12-10", plot=dict(entry=100, mark=110-i,
                        observed=at.isoformat())) for i in (1, 2)]
        sample(db_session, OWNER, "SPY", at, stale, rows, details,
               dict(source=source, ranks=[1, 2], focus="net_pop"), 1)
    first, last = client.get(URL).json()["trials"]
    assert first["pnl"] == 9 and first["alternative"] == 8
    assert last["status"] == "stale" and last["pnl"] is None
    assert client.get(URL+"&strategy=long_put&extra=3").json()["trials"][0]["pnl"] == 6
    assert not client.get(URL+"&strategy=long_call").json()["trials"]
    assert client.get(URL+"&extra=-1").status_code == 422
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: dict(USER, sub="bob"))
    assert not client.get(URL).json()["trials"]


def test_journal_stream(desk, monkeypatch):
    from app.api.routes import live
    from unittest.mock import Mock, AsyncMock
    from app.services import discovery_news, research_log
    from tests.test_live_discovery import ROOT, OPTIONS, events, AT
    client, _ = desk
    monkeypatch.setattr(live, "time", Mock(time=lambda: AT.timestamp()))
    archive = Mock()
    monkeypatch.setattr(research_log, "archive", archive)
    monkeypatch.setattr(discovery_news, "headlines", AsyncMock(return_value=[]))
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: dict(USER, exp=AT.timestamp()+60))
    frames = events(client.get(ROOT+"all/SPY", params=OPTIONS, headers={
        "X-Session-Preview":"include", "X-Discovery-Analysis":"qwen",
        "X-Discovery-Details":"include", "X-Research-Samples":"include"}))
    assert frames[0]["details"] and archive.call_args.args[:2] == (OWNER, "SPY")


def test_research_auth_required():
    from fastapi.testclient import TestClient
    with TestClient(app) as client:
        for path in (URL, "/api/v1/research/catalog"):
            assert client.get(path).status_code == 401


def test_archive_catalog(api_client, db_session, monkeypatch):
    from app.database.repositories.research import record
    client, _ = api_client
    monkeypatch.setitem(app.dependency_overrides, get_db_session, lambda: db_session)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: USER)
    for when in [T, T+timedelta(seconds=1)]:
        record(db_session, OWNER, "assessment", "demo", when, {})
    record(db_session, "x"*64, "replay", "foreign", T, {})
    record(db_session, OWNER, "account", "private", T, {})
    entries = client.get("/api/v1/research/catalog").json()
    assert len(entries) == 1 and entries[0]["series"] == "demo"
