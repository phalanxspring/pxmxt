"""Public desk assets contain only local code and use the original route boundary."""
from fastapi.testclient import TestClient

from app.main import app
from app.web.bundle import render


def test_compact_dashboard_assets():
    with TestClient(app) as client:
        for asset, marker in [("dashboard.js", "function openShadow()"),
                              ("dashboard.css", "#pxModel dl")]:
            response = client.get("/dashboard/" + asset)
            assert response.status_code == 200
            assert response.text == render(asset)
            assert marker in response.text
            assert response.headers["cache-control"] == "no-store"
        assert client.get("/dashboard/analysis.js").status_code == 404
        assert client.get("/dashboard/desk/manual.js").status_code == 404
