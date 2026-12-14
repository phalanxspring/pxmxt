import pytest
from fastapi.testclient import TestClient

from app.hosted import hosted

ORIGIN = "https://paper.example"
HEADERS = {"x-forwarded-proto":"https","origin":ORIGIN}


@pytest.fixture
def public(monkeypatch):
    monkeypatch.setenv("DASHBOARD_ORIGIN", ORIGIN)
    monkeypatch.setenv("DASHBOARD_TUNNEL_IP", "192.0.2.1")
    with TestClient(hosted, base_url=ORIGIN, client=("192.0.2.1", 4567),
                    headers=HEADERS, follow_redirects=False) as client:
        yield client


def test_public_routes(public):
    assert public.get("/").headers["location"] == "/dashboard"
    for path in ["/dashboard","/dashboard/dashboard.js","/health"]:
        r = public.get(path)
        assert r.status_code == 200
        assert "no-store" in r.headers["cache-control"]
    for path in ["/openapi.json","/docs","/lab.js","/api/v1/market-data/option-chains/SPY"]:
        assert public.get(path).status_code == 404
    for path in ["/dashboard/session","/api/v1/paper/orders","/api/v1/alerts",
                 "/api/v1/research/accounts/demo"]:
        assert public.get(path).status_code == 401
    assert public.post("/dashboard/auth/start", json={},headers={"x-dashboard":"signin"}).status_code == 200


def test_origin_checks(public, monkeypatch):
    for headers in [{"host":"bad.example"},{"x-forwarded-proto":"http"}]:
        assert public.get("/dashboard", headers=headers).status_code == 403
    assert public.post("/dashboard/auth/start", headers={"origin":"https://other.example"}).status_code == 403
    assert public.post("/dashboard/auth/start",content=b"0"*16385).status_code == 413
    monkeypatch.setenv("DASHBOARD_TUNNEL_IP","192.0.2.2")
    assert public.get("/dashboard",headers={"x-forwarded-for":"192.0.2.2"}).status_code == 403


@pytest.mark.parametrize("path",["/api/v1/paper/preview","/api/v1/paper/orders/example",
                                 "/api/v1/paper/orders","/api/v1/paper/orders/example/"])
def test_no_order_writes(public,path):
    for method in ("POST","PUT","PATCH","DELETE"):
        assert public.request(method,path,json={}).status_code==405
