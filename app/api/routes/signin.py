"""One-use authorization codes for the single-process development dashboard."""
import hashlib
import os
import secrets
from base64 import urlsafe_b64encode
from threading import Lock
from time import monotonic
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials

from app.api.auth import _auth_settings, get_current_user

router = APIRouter(prefix="/dashboard/auth", include_in_schema=False)
_PENDING = {}
# Single-process hosted boundary. JWT validation still runs on each private route.
_ISSUED = {}


def remember_exchange(token):
    now = monotonic()
    with _LOCK:
        for key, expiry in list(_ISSUED.items()):
            if expiry <= now:
                del _ISSUED[key]
        if len(_ISSUED) >= 1024:
            raise HTTPException(503, "Dashboard session capacity reached")
        _ISSUED[hashlib.sha256(token.encode()).digest()] = now + 12 * 3600


def from_exchange(values):
    if len(values) != 1 or not values[0].startswith("Bearer "):
        return False
    key = hashlib.sha256(values[0][7:].encode()).digest()
    with _LOCK:
        return _ISSUED.get(key, 0) > monotonic()


_LOCK = Lock()
TTL = 300
HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def _settings(request):
    origin = os.getenv("DASHBOARD_ORIGIN", "http://127.0.0.1:8766").rstrip("/")
    parsed = urlsplit(origin)
    if (not parsed.hostname or parsed.username is not None
            or origin != f"{parsed.scheme}://{parsed.netloc}"
            or not (parsed.scheme == "https" or (
                parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}))):
        raise HTTPException(503, "Invalid dashboard configuration")
    if (request.headers.get("origin") != origin or request.headers.get("host") != parsed.netloc
            or request.headers.get("x-dashboard") != "signin"):
        raise HTTPException(403, "Use the configured dashboard origin")
    try:
        issuer, audience, _ = _auth_settings()
    except RuntimeError:
        raise HTTPException(503, "Sign-in is not configured") from None
    host = urlsplit(issuer)
    if not host.hostname or host.username is not None:
        raise HTTPException(503, "Invalid issuer")
    client = os.getenv("AUTHENTIK_CLIENT_ID", "").strip() or audience
    return f"https://{host.netloc}/application/o/", client, origin + "/dashboard"


@router.post("/start")
def start(request: Request):
    base, client, redirect = _settings(request)
    state, binding, verifier = (secrets.token_urlsafe(32) for _ in range(3))
    challenge = urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    with _LOCK:
        now = monotonic()
        for key in list(_PENDING):
            if _PENDING[key][0] <= now:
                del _PENDING[key]
        if len(_PENDING) >= 256:
            raise HTTPException(429, "Too many pending sign-ins")
        _PENDING[state] = (now + TTL, binding, verifier)
    query = urlencode(dict(client_id=client, redirect_uri=redirect, response_type="code",
                           scope="openid profile", state=state, code_challenge=challenge,
                           code_challenge_method="S256"))
    return JSONResponse({"url": base+"authorize/?"+query, "binding": binding}, headers=HEADERS)


@router.post("/exchange")
async def exchange(request: Request):
    base, client, redirect = _settings(request)
    # Parse explicitly so malformed input is never reflected in a validation error.
    try:
        body = await request.json()
    except (ValueError, RecursionError):
        raise HTTPException(400, "Invalid sign-in response") from None
    if not isinstance(body, dict) or any(
        not isinstance(body.get(key), str) or not body[key].isascii() or not 1 <= len(body[key]) <= size
        for key, size in (("state", 43), ("binding", 43), ("code", 4096))
    ):
        raise HTTPException(400, "Invalid sign-in response")
    state = body["state"]
    with _LOCK:
        pending = _PENDING.get(state)
        if (not pending or pending[0] <= monotonic()
                or not secrets.compare_digest(pending[1], body["binding"])):
            raise HTTPException(400, "Sign-in expired or invalid")
        del _PENDING[state]
    form = dict(grant_type="authorization_code", client_id=client, code=body["code"],
                redirect_uri=redirect, code_verifier=pending[2])
    secret = os.getenv("AUTHENTIK_CLIENT_SECRET")
    if secret:
        form["client_secret"] = secret
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=8, follow_redirects=False) as http:
            response = await http.post(base+"token/", data=form)
            response.raise_for_status()
            data = response.json()
            token = data["access_token"]
            if (not isinstance(token, str) or not token or not token.isascii()
                    or str(data.get("token_type", "")).lower() != "bearer"):
                raise ValueError()
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(502, "Authenticator did not return a usable token") from None
    from starlette.concurrency import run_in_threadpool
    await run_in_threadpool(get_current_user, HTTPAuthorizationCredentials(
        scheme="Bearer", credentials=token))
    if request.scope.get("pxmxt.hosted"):
        remember_exchange(token)
    return JSONResponse({"access_token": token}, headers=HEADERS)
