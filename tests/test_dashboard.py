from fastapi.testclient import TestClient

from app.api.auth import get_current_user
from app.main import app


def test_dashboard_boundary(monkeypatch):
    with TestClient(app) as client:
        for path in ("", "/dashboard.css", "/dashboard.js"):
            response = client.get("/dashboard" + path)
            assert response.status_code == 200
            assert response.headers["cache-control"] == "no-store"
            assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
            assert response.headers["x-content-type-options"] == "nosniff"
        assert client.get("/dashboard/main.py").status_code == 404
        assert client.get("/dashboard/session").status_code == 401
        monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: {"sub": "demo"})
        session = client.get("/dashboard/session")
        assert session.status_code == 204 and not session.content
        assert "set-cookie" not in session.headers


def test_dashboard_health(monkeypatch):
    from unittest.mock import AsyncMock
    from app.services import dashboard_health as checks
    monkeypatch.setattr(checks, "_last", None)
    monkeypatch.setattr(checks, "_schwab", AsyncMock(return_value="reachable"))
    monkeypatch.setattr(checks, "_qwen", AsyncMock(side_effect=TimeoutError()))
    with TestClient(app) as client:
        assert client.get("/dashboard/health").status_code == 401
        checks._schwab.assert_not_called()
        monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: {"sub":"demo"})
        data = client.get("/dashboard/health").json()
        assert data["node"] == "responding"
        assert data["qwen"] == "unavailable"
        assert data["schwab"] == "reachable"
        assert client.get("/dashboard/health").json() == data
        checks._schwab.assert_awaited_once()


def test_model_listing(monkeypatch):
    import asyncio
    import httpx
    from app.services import dashboard_health as checks

    def handler(request):
        assert request.url.path == "/v1/models"
        assert "authorization" not in request.headers
        return httpx.Response(200, json={"data":[{"id":"qwen/qwen3-14b"}]})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client(
        transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setenv("DASHBOARD_QWEN_HOST", "192.168.0.1")
    assert asyncio.run(checks._qwen()) == "listed"
    monkeypatch.setenv("DASHBOARD_QWEN_HOST", "8.8.8.8")
    assert asyncio.run(checks._qwen()) == "not_configured"


def test_discovery_session_boundaries():
    from datetime import datetime
    from app.api.routes.dashboard import market_headers

    for instant, state, remaining in [
        ("2026-12-13T14:30:00+00:00", "closed", 86400),
        ("2026-12-14T14:29:59+00:00", "closed", 1),
        ("2026-12-14T14:30:00+00:00", "open", 23400),
        ("2026-11-27T17:59:59+00:00", "open", 1),
        ("2026-11-27T18:00:00+00:00", "closed", 68.5*3600),
        ("2026-07-03T13:30:00+00:00", "closed", 3*86400),
    ]:
        headers = market_headers(datetime.fromisoformat(instant))
        assert headers["X-Discovery-Session"] == state
        assert int(headers["X-Discovery-Transition-Ms"]) == remaining*1000
