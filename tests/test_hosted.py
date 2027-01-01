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


def test_hosted_signin_only(public):
    html = public.get("/dashboard").text
    assert "PK LOGIN" in html
    assert 'id="manual"' not in html and 'id="token"' not in html


def test_hosted_exchange_only(public, monkeypatch):
    from app.api import auth as auth_module
    from types import SimpleNamespace
    from app.api.routes import signin
    import httpx
    from urllib.parse import parse_qs, urlsplit

    monkeypatch.setattr(signin, "_ISSUED", {})
    monkeypatch.setattr(signin, "monotonic", lambda: 100)
    auth = {"authorization": "Bearer synthetic"}
    jwks = SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key="mock"))
    monkeypatch.setattr(auth_module, "_get_jwks_client", lambda url: jwks)
    monkeypatch.setattr(auth_module.jwt, "decode", lambda *a, **kw: {"sub":"test"})
    assert public.get("/dashboard/session", headers=auth).status_code == 401
    start = public.post("/dashboard/auth/start", json={}, headers={"x-dashboard":"signin"}).json()
    state = parse_qs(urlsplit(start["url"]).query)["state"][0]

    async def post(*args, **kwargs):
        return httpx.Response(200, json={"access_token":"synthetic","token_type":"Bearer"},
                              request=httpx.Request("POST","https://auth.invalid/token"))

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    monkeypatch.setattr(signin, "get_current_user", lambda creds: {})
    assert public.post("/dashboard/auth/exchange",headers={"x-dashboard":"signin"},
                       json={"state":state,"code":"example","binding":start["binding"]}).status_code == 200
    assert public.get("/dashboard/session", headers=auth).status_code == 204
    assert not signin.from_exchange(["Bearer synthetic"] * 2)
    assert not signin.from_exchange(["Bearer unrelated"])
    monkeypatch.setattr(signin, "monotonic", lambda: 43300)
    assert public.get("/dashboard/session", headers=auth).status_code == 401


def test_chart_boundary(public,monkeypatch):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import discovery_chart
    path="/dashboard/discovery-bars?symbol=QQQ"
    assert public.get(path).status_code==401
    assert public.post(path,json={}).status_code==405
    monkeypatch.setitem(app.dependency_overrides,paired,lambda:"paired")
    monkeypatch.setattr(discovery_chart,"recent",lambda symbol:[[1000,1,2,1,2,10]])
    response=public.get(path)
    assert response.json()==dict(bars=[[1000,1,2,1,2,10]],execution_allowed=False,symbol="QQQ")
    assert "no-store" in response.headers["cache-control"]


def test_paper_session_boundary(public,monkeypatch):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import session_paper
    path="/dashboard/paper-session"
    assert public.get(path).status_code==401
    assert public.post(path,json={}).status_code==405
    monkeypatch.setitem(app.dependency_overrides,paired,lambda:"paired")
    monkeypatch.setattr(session_paper,"report",lambda root,day:{"entries":0})
    response=public.get(path)
    assert response.json()==dict(execution_allowed=False,report={"entries":0})
    assert "no-store" in response.headers["cache-control"]


def test_comparison_range_boundary(public,monkeypatch,tmp_path):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import session_paper
    path="/dashboard/paper-session?start=2026-01-01"
    assert public.get(path+"&end=2026-12-31").status_code==401
    monkeypatch.setitem(app.dependency_overrides,paired,lambda:"paired")
    monkeypatch.setattr(session_paper,"ROOT",tmp_path)
    for suffix in ("","&end=2025-12-31","&end=2027-01-02","&end=bad","&end=2026-02-01&day=2026-01-01"):
        assert public.get(path+suffix).status_code==422
    response=public.get(path+"&end=2026-12-31")
    assert "no-store" in response.headers["cache-control"]
    assert response.json()["execution_allowed"] is False
    assert response.json()["comparison"]["groups"]=={}


def test_memory_status_boundary(public,monkeypatch,tmp_path):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import session_paper
    path="/dashboard/paper-session?integration=true"
    assert public.get(path).status_code==401
    monkeypatch.setitem(app.dependency_overrides,paired,lambda:"paired")
    monkeypatch.setattr(session_paper,"ROOT",tmp_path)
    response=public.get(path)
    assert response.json()["execution_allowed"] is False
    assert len(response.json()["integration"]["portfolios"])==3
    assert "no-store" in response.headers["cache-control"]
    assert public.get(path+"&day=2026-12-16").status_code==422


def test_archive_access(public,monkeypatch,tmp_path):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import session_paper
    path='/dashboard/closing-reports'
    assert public.get(path).status_code==401
    monkeypatch.setitem(app.dependency_overrides,paired,lambda:'paired')
    monkeypatch.setattr(session_paper,'ROOT',tmp_path)
    response=public.get(path)
    assert response.json()['execution_allowed'] is False
    assert 'no-store' in response.headers['cache-control']
    assert public.get(path+'?day=2026-12-25').status_code==404
    assert public.get(path+'?day=invalid').status_code==422
    assert public.post(path).status_code==405


def test_power_boundary(public,monkeypatch,tmp_path):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import qwen_power as p
    monkeypatch.setattr(p,"HOME",tmp_path)
    path="/dashboard/qwen-power"
    assert public.get(path).status_code==401
    monkeypatch.setitem(app.dependency_overrides,paired,lambda:"paired")
    headers={"X-Dashboard":"qwen-power"}
    assert public.post(path,json={"action":"wake"}).status_code==403
    assert public.post(path,json={"action":"wake"},headers=headers).status_code==503
    p.save("status",dict(at=p.time.time(),mode="monitor",reason="Blocked",guard="unlocked"))
    assert public.get(path).json()["execution_allowed"] is False
    assert public.post(path,json={"action":"shutdown","confirm":True},headers=headers).status_code==409
    assert public.post(path,json={"action":"other"},headers=headers).status_code==422
    assert public.post(path,json={"action":"wake"},headers=headers).status_code==202
    assert p.load("command")["action"]=="wake"


def test_discovery_session_prices(public,monkeypatch):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import discovery_chart
    path="/dashboard/discovery-bars?symbol=QQQ&sessions=true"
    assert public.get(path).status_code==401
    monkeypatch.setitem(app.dependency_overrides,paired,lambda:"paired")
    def bars(symbol,*,full):
        assert symbol=="QQQ" and full
        return []
    monkeypatch.setattr(discovery_chart,"recent",bars)
    response=public.get(path)
    data=response.json()
    assert data["execution_allowed"] is False
    assert data["prices"]==dict(close=None,premarket=None,after=None)
    assert data["windows"] and "no-store" in response.headers["cache-control"]


def test_portfolio_limit_boundary(public,monkeypatch,tmp_path):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import session_paper,paper_limits
    path="/dashboard/paper-limits"
    headers={"X-Dashboard":"paper-limits"}
    monkeypatch.setattr(session_paper,"ROOT",tmp_path)
    assert public.get(path).status_code==401
    assert public.post(path,json={},headers=headers).status_code==401
    monkeypatch.setitem(app.dependency_overrides,paired,lambda:"paired")
    r=public.get(path)
    assert "no-store" in r.headers["cache-control"]
    data=r.json()["limits"]
    assert data["revision"]==0 and not paper_limits.load(tmp_path).active()
    assert public.post(path,json=data).status_code==403
    for bad in [None,-1,0,True,1.5,"100",100000001]:
        data["daily_loss"]=dict(enabled=True,value=bad)
        assert public.post(path,json=data,headers=headers).status_code==422
    data["daily_loss"]=dict(enabled=False,value=4200)
    saved=public.post(path,json=data,headers=headers).json()
    assert saved["execution_allowed"] is False
    assert not paper_limits.load(tmp_path).active()
    assert public.post(path,json=data,headers=headers).status_code==409
    data=saved["limits"]
    data["daily_loss"]["enabled"]=True
    assert public.post(path,json=data,headers=headers).status_code==200
    assert paper_limits.load(tmp_path).active()=={"daily_loss":4200}
    assert public.get(path).json()["limits"]["revision"]==2


def test_instrument_boundary(public,monkeypatch):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import discovery_instruments as d
    path="/dashboard/instrument?symbol="
    assert public.get(path+"NDX").status_code==401
    assert public.post(path+"NDX",json={}).status_code==405
    monkeypatch.setitem(app.dependency_overrides,paired,lambda:"paired")
    monkeypatch.setattr(d,"index",lambda days:dict(days=days))
    monkeypatch.setattr(d,"futures",lambda root,now:dict(points=[]))
    assert public.get(path+"NDX&dte=61").status_code==422
    assert public.get(path+"%2FCL").status_code==422
    assert public.get(path+"NDX&dte=60").json()["days"]==60
    response=public.get(path+"%2FNQ")
    assert response.json()==dict(symbol="/NQ",name="E-mini Nasdaq-100 Futures",
                                 points=[],execution_allowed=False)
    assert "no-store" in response.headers["cache-control"]


def test_automatic_holdings_boundary(public,monkeypatch,tmp_path):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import session_paper
    archive="/dashboard/paper-session?fills=true"
    assert public.get(archive).status_code==401
    path="/dashboard/paper-session?holdings=true"
    assert public.get(path).status_code==401
    assert public.post(path,json={}).status_code==405
    monkeypatch.setitem(app.dependency_overrides,paired,lambda:"paired")
    monkeypatch.setattr(session_paper,"ROOT",tmp_path)
    assert public.get(path+"&integration=true").status_code==422
    result=public.get(path)
    assert result.json()["execution_allowed"] is False
    assert result.json()["holdings"]["positions"]==[]
    assert public.get(archive+"&holdings=true").status_code==422
    assert public.get(archive+"&offset=-1").status_code==422
    saved=public.get(archive+"&day=2026-12-31")
    assert saved.json()==dict(execution_allowed=False,history=dict(days=[],rows=[],more=False))
    assert "no-store" in saved.headers["cache-control"]
    assert "no-store" in result.headers["cache-control"]


def test_recovery_range(public,monkeypatch,tmp_path):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import session_paper
    path="/dashboard/paper-session?recovery=true&start=2026-01-01"
    assert public.get(path+"&end=2026-01-01").status_code==401
    monkeypatch.setitem(app.dependency_overrides,paired,lambda:"paired")
    monkeypatch.setattr(session_paper,"ROOT",tmp_path)
    for suffix in ("","&end=2025-12-31","&end=2026-04-01","&end=2026-01-02&holdings=true"):
        assert public.get(path+suffix).status_code==422
    result=public.get(path+"&end=2026-03-31")
    assert "no-store" in result.headers["cache-control"]
    assert result.json()["execution_allowed"] is False
    assert len(result.json()["recovery"]["groups"])==4


def test_qqq_profit_boundary(public,monkeypatch,tmp_path):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import session_paper
    url="/dashboard/paper-session?profitability=2026-12-28"
    assert public.get(url).status_code==401
    monkeypatch.setitem(app.dependency_overrides,paired,lambda:"paired")
    monkeypatch.setattr(session_paper,"ROOT",tmp_path)
    assert public.get(url+"&recovery=true").status_code==422
    result=public.get(url)
    assert result.json()["execution_allowed"] is False
    assert "no-store" in result.headers["cache-control"]
    assert result.json()["profitability"]["day"]=="2026-12-28"


def test_private_shadow_card(public, monkeypatch, tmp_path):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import shadow_dashboard as ui
    from review.publish_scorecard import aggregate
    import json
    path = '/dashboard/shadow-scorecard'
    monkeypatch.setattr(ui, "FILE", tmp_path/"card.json")
    assert public.get(path).status_code == 401
    assert public.post(path).status_code == 405
    monkeypatch.setitem(app.dependency_overrides, paired, lambda: 'paired')
    assert public.get(path).json() == dict(execution_allowed=False, scorecard=None)
    data = aggregate({"2026-12-29": {"gap": "missing or invalid paper close"}})
    ui.FILE.write_text(json.dumps(data))
    response = public.get(path)
    assert "no-store" in response.headers["cache-control"]
    assert response.json() == dict(execution_allowed=False, scorecard=data)
    ui.FILE.write_text('{"secret":"private-record"}')
    response = public.get(path)
    assert response.status_code == 503 and 'private-record' not in response.text


def test_paper_lab_private(public, monkeypatch, tmp_path):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import paper_lab
    path = '/dashboard/paper-lab'
    monkeypatch.setattr(paper_lab, 'FOLDER', tmp_path)
    assert public.get(path).status_code == 401
    assert public.post(path).status_code == 405
    monkeypatch.setitem(app.dependency_overrides, paired, lambda: 'paired')
    assert public.get(path).json() == dict(execution_allowed=False, days=[], report=None)
    assert public.get(path+'?day=2026-12-29').status_code == 404
    assert public.get(path+'?day=invalid').status_code == 422
    file = tmp_path/'2026-12-29.json'
    file.write_text('{"day":"2026-12-29","archive":false,"screens":{},"portfolios":{}}')
    r = public.get(path+'?day=2026-12-29')
    assert r.json()['execution_allowed'] is False
    assert 'no-store' in r.headers['cache-control']
    file.write_text('{"token":"private"}')
    r = public.get(path)
    assert r.status_code == 503 and 'private' not in r.text


def test_shadow_board_private(public, monkeypatch, tmp_path):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import shadow_board
    monkeypatch.setattr(shadow_board, "ROOT", tmp_path)
    path = "/dashboard/shadow-scorecard?portfolio=control"
    assert public.get(path).status_code == 401
    monkeypatch.setitem(app.dependency_overrides, paired, lambda: "paired")
    r = public.get(path)
    assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    assert r.json()["execution_allowed"] is False
    assert set(r.json()["board"]["groups"]) == set(shadow_board.GROUPS)
    assert public.get(path+"&period=10000").status_code == 422


def test_archive_chart_private_readonly(public,monkeypatch,tmp_path):
    from app.api.routes.ticket import paired
    from app.hosted import app
    from app.services import qqq_history, discovery_chart
    path="/dashboard/discovery-bars?symbol=QQQ&archive=true"
    assert public.get(path).status_code==401
    monkeypatch.setitem(app.dependency_overrides,paired,lambda:"paired")
    monkeypatch.setattr(qqq_history,"ROOT",tmp_path)
    monkeypatch.setattr(discovery_chart,"recent",lambda *_:1/0)
    r=public.get(path)
    assert r.status_code==200 and "no-store" in r.headers["cache-control"]
    assert r.json()["execution_allowed"] is False and r.json()["samples"]==[]
    assert public.post(path,json={}).status_code==405
