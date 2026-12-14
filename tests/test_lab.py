from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from app.services import assessments
from demo.lab import GROUPS, app

HEADERS = {"origin": "http://127.0.0.1:8765", "x-lab": "compare"}
DATA = dict(group="income", days=7, profile="high_probability_income")


@pytest.mark.parametrize("days", [0, 7, 28])
@pytest.mark.parametrize("group", GROUPS)
def test_synthetic_study(monkeypatch, days, group):
    select = AsyncMock(return_value='{"highlight":"net_pop"}')
    monkeypatch.setattr(assessments, "_select", select)
    with TestClient(app, base_url=HEADERS["origin"]) as client:
        r = client.post("/compare", json=dict(DATA, days=days, group=group), headers=HEADERS)
        assert r.status_code == 200
        report = r.json()["report"]
        assert report["status"] == "selected" and report["highlight"] == "net_pop"
        assert not report["execution_allowed"] and report["research_mode"]
        assert {e["strategy"] for e in report["evidence"]} == set(GROUPS[group])


def test_boundaries(monkeypatch):
    select = AsyncMock(side_effect=httpx.ReadTimeout("timeout"))
    monkeypatch.setattr(assessments, "_select", select)
    with TestClient(app, base_url=HEADERS["origin"]) as client:
        assert client.get("/").status_code == 200
        assert client.get("/lab.py").status_code == 404
        assert client.get("/", headers={"host":"external.invalid"}).status_code == 400
        assert client.post("/compare", json=DATA).status_code == 403
        assert client.post("/compare", json=dict(DATA, endpoint="test"), headers=HEADERS).status_code == 422
        select.assert_not_called()
        report = client.post("/compare", json=DATA, headers=HEADERS).json()["report"]
        assert report["status"] == "fallback" and report["highlight"] == "maximum_loss"


@pytest.mark.parametrize("endpoint", ["http://8.8.8.8:1234/v1", "http://169.254.169.254:1234/v1",
                                      "http://user@127.0.0.1:1234/v1", "http://127.0.0.1:1234/v1?url=x"])
def test_invalid_endpoint(endpoint):
    import asyncio
    with pytest.raises(ValueError):
        asyncio.run(assessments._select("test", [], None, endpoint=endpoint))
