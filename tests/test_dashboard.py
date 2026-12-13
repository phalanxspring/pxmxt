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
