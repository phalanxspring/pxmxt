import hashlib
from base64 import urlsafe_b64encode
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException

from app.api.routes import signin
from app.main import app

ORIGIN = "http://127.0.0.1:8766"
START = "/dashboard/auth/start"
EXCHANGE = "/dashboard/auth/exchange"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(signin, "_PENDING", {})
    monkeypatch.setenv("AUTHENTIK_ISSUER", "https://auth.invalid/application/o/desk/")
    monkeypatch.setenv("AUTHENTIK_AUDIENCE", "demo")
    monkeypatch.setenv("AUTHENTIK_JWKS_URL", "https://auth.invalid/keys")
    monkeypatch.setenv("DASHBOARD_ORIGIN", ORIGIN)
    monkeypatch.delenv("AUTHENTIK_CLIENT_ID", raising=False)
    monkeypatch.delenv("AUTHENTIK_CLIENT_SECRET", raising=False)
    with TestClient(app, base_url=ORIGIN, headers={"origin":ORIGIN,"x-dashboard":"signin"}) as c:
        yield c


def begin(client):
    response = client.post(START)
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    url = urlsplit(data["url"])
    assert url.hostname == "auth.invalid" and url.path == "/application/o/authorize/"
    args = parse_qs(url.query)
    assert args["redirect_uri"] == [ORIGIN+"/dashboard"]
    assert args["client_id"] == ["demo"]
    assert args["code_challenge_method"] == ["S256"]
    assert "code_verifier" not in args and "client_secret" not in args
    return dict(state=args["state"][0], code="sample", binding=data["binding"]), args["code_challenge"][0]


@pytest.mark.parametrize("confidential", [True,False])
def test_exchange(client, monkeypatch, confidential):
    if confidential:
        monkeypatch.setenv("AUTHENTIK_CLIENT_SECRET","example")
    body, challenge = begin(client)
    verified = []

    async def post(self, url, data):
        assert url == "https://auth.invalid/application/o/token/"
        digest = hashlib.sha256(data["code_verifier"].encode()).digest()
        assert urlsafe_b64encode(digest).decode().rstrip("=") == challenge
        assert data.get("client_secret") == ("example" if confidential else None)
        assert data["code"] == "sample" and data["redirect_uri"] == ORIGIN+"/dashboard"
        return httpx.Response(200, json=dict(token_type="Bearer", access_token="synthetic",
                                             refresh_token="discard", id_token="discard"),
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    monkeypatch.setattr(signin, "get_current_user", lambda creds: verified.append(creds.credentials))
    assert client.post(EXCHANGE, json=dict(body,binding="other")).status_code == 400
    response = client.post(EXCHANGE,json=body)
    assert response.json() == {"access_token":"synthetic"}
    assert response.headers["cache-control"] == "no-store"
    assert verified == ["synthetic"]
    assert client.post(EXCHANGE,json=body).status_code == 400


def test_csrf_expired(client, monkeypatch):
    for headers in ({"origin":"https://example.invalid"},{"host":"other"},{"x-dashboard":""}):
        assert client.post(START, headers=headers).status_code == 403
    body, _ = begin(client)
    monkeypatch.setattr(signin,"monotonic",lambda: float("inf"))
    assert client.post(EXCHANGE,json=body).status_code == 400


@pytest.mark.parametrize("status", [400,302,200])
def test_reject(client,monkeypatch,status):
    body, _ = begin(client)

    async def post(self, url, data):
        return httpx.Response(status,json={"token_type":"bearer","access_token":"private-data"},
                              request=httpx.Request("POST",url))

    def reject(creds):
        raise HTTPException(401,"Invalid access token")

    monkeypatch.setattr(httpx.AsyncClient,"post",post)
    monkeypatch.setattr(signin,"get_current_user",reject)
    response = client.post(EXCHANGE,json=body)
    assert response.status_code == (401 if status==200 else 502)
    assert "private-data" not in response.text
