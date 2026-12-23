import json
import time
from urllib.parse import urlsplit, parse_qs

import pytest
from fastapi.testclient import TestClient
from schwab import auth

from app.api.routes import schwab_reconnect as flow
from app.api.auth import get_current_user
from app.main import app
from app.hosted import hosted
from tests.support.schwab_credentials import make_schwab_credentials
from tests.test_schwab_auth import oauth_environment

START = "/dashboard/schwab/start"
RETURN = "/dashboard/schwab/callback"


@pytest.fixture
def browser(monkeypatch,oauth_environment):
    monkeypatch.setenv("DASHBOARD_ORIGIN",flow.ORIGIN)
    monkeypatch.setenv("DASHBOARD_TUNNEL_IP","192.0.2.1")
    monkeypatch.setattr(flow,"_pending",None)
    monkeypatch.setattr(flow.ticket_broker,"authorized",lambda _:True)
    monkeypatch.setattr(auth.OAuth2Client,"fetch_token",lambda *a,**k:make_schwab_credentials()["token"])
    with TestClient(hosted,base_url=flow.ORIGIN,client=("192.0.2.1",4567),
                    headers={"x-forwarded-proto":"https","origin":flow.ORIGIN,
                             "x-dashboard":"schwab-reconnect"},follow_redirects=False) as c:
        yield c


def login(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides,get_current_user,
                        lambda:dict(iss="test",sub="paired",exp=time.time()+1000))


def begin(browser):
    response = browser.post(START,json={})
    assert response.status_code==200
    cookie = response.headers["set-cookie"].lower()
    assert all(x in cookie for x in ("httponly","secure","samesite=lax","max-age=300"))
    url = urlsplit(response.json()["url"])
    assert url.hostname=="api.schwabapi.com"
    params = parse_qs(url.query)
    assert params["redirect_uri"]==[flow.CALLBACK]
    return params["state"][0]


def test_boundary(browser,monkeypatch):
    assert browser.post(START,json={}).status_code==401
    login(monkeypatch)
    assert browser.get(START).status_code==405
    assert browser.post(RETURN,json={}).status_code==405
    for headers in ({"origin":"https://other.example"},{"x-dashboard":"balances"}):
        assert browser.post(START,json={},headers=headers).status_code==403
    monkeypatch.setattr(flow.ticket_broker,"authorized",lambda _:False)
    assert browser.post(START,json={}).status_code==403


@pytest.mark.parametrize("existing",[True,False])
def test_exchange(browser,monkeypatch,oauth_environment,existing):
    login(monkeypatch)
    p = oauth_environment
    p.parent.mkdir(mode=0o700)
    if existing:
        p.write_text(json.dumps(make_schwab_credentials(access_token="previous")))
        p.chmod(0o600)
    else:
        p.with_name(p.name+".recovery").touch(mode=0o600)
    state = begin(browser)
    args = {"state":state,"code":"synthetic+code@"}
    result = browser.get(RETURN,params=args)
    assert result.status_code==303 and result.headers["location"]=="/dashboard#schwab-connected"
    assert "synthetic" not in str(result.headers) and not result.content
    assert "no-store" in result.headers["cache-control"]
    assert p.stat().st_mode & 0o777==0o600
    assert not p.with_name(p.name+".recovery").exists()
    assert len(list(p.parent.glob(".schwab-credential-archive-*")))==int(existing)
    assert browser.get(RETURN,params=args).headers["location"].endswith("-failed")
    assert flow.schwab_auth.get_schwab_client() is not None


@pytest.mark.parametrize("case",["wrong","expired","owner","missing","duplicate","denied","failed","changed"])
def test_refusals(browser,monkeypatch,oauth_environment,case):
    login(monkeypatch)
    p = oauth_environment
    p.parent.mkdir(mode=0o700)
    p.write_text("preserve")
    state = begin(browser)
    args = dict(code="synthetic",state=state)
    if case=="wrong":
        args["state"]="wrong"
    if case=="missing":
        browser.cookies.clear()
    if case=="expired":
        monkeypatch.setattr(flow,"time",type("Clock",(),{"monotonic":lambda:float("inf")}))
    if case=="duplicate":
        args["code"]=["one","two"]
    if case=="owner":
        monkeypatch.setattr(flow.ticket_broker,"authorized",lambda _:False)
    if case=="denied":
        args["error"]="access_denied"
    if case=="failed":
        monkeypatch.setattr(auth.OAuth2Client,"fetch_token",lambda *a,**kw:{})
    if case=="changed":
        begin(browser)
    response=browser.get(RETURN,params=args)
    assert response.headers["location"].endswith("-cancelled" if case=="denied" else "-failed")
    assert p.read_text()=="preserve"
