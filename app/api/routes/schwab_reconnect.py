"""Single-worker, single-use Schwab reconnect for the paired dashboard owner."""
from dataclasses import dataclass
import logging
import math
import os
import secrets
from threading import Lock
import time
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app.api.auth import get_current_user
from app.api.routes.research import Owner
from app.data.providers import schwab_auth
from app.services import ticket_broker

router = APIRouter(prefix="/schwab", include_in_schema=False)
ORIGIN = "https://api.nasdaq.it.com"
CALLBACK = ORIGIN + "/dashboard/schwab/callback"
COOKIE = "__Host-pxmxt-schwab"
HEADERS = {"Cache-Control":"private, no-store","Referrer-Policy":"no-referrer"}
_lock = Lock()
_log = logging.getLogger(__name__)


@dataclass(frozen=True, repr=False)
class Flow:
    owner: str
    binding: str
    deadline: float
    expiry: float
    context: object


_pending: Flow | None = None


@router.post("/start")
def start(request: Request, owner: Owner, claims: dict = Depends(get_current_user)):
    global _pending
    if (os.getenv("DASHBOARD_ORIGIN") != ORIGIN
            or request.headers.getlist("origin") != [ORIGIN]
            or request.headers.getlist("x-dashboard") != ["schwab-reconnect"]
            or request.headers.get("content-type") != "application/json"
            or not ticket_broker.authorized(owner)):
        raise HTTPException(403)
    expiry = claims.get("exp")
    if type(expiry) not in (int,float) or not math.isfinite(expiry) or expiry <= time.time()+30:
        raise HTTPException(401)
    if not _lock.acquire(blocking=False):
        raise HTTPException(409)
    try:
        from schwab import auth
        settings = schwab_auth.SchwabOAuthSettings.from_environment()
        context = auth.get_auth_context(settings.api_key, CALLBACK, state=secrets.token_hex(32))
        binding = secrets.token_hex(32)
        _pending = Flow(owner,binding,time.monotonic()+300,expiry,context)
        response = JSONResponse({"url":context.authorization_url},headers=HEADERS)
        response.set_cookie(COOKIE,binding,max_age=300,secure=True,httponly=True,
                            samesite="lax",path="/")
        _log.warning("Schwab reconnect: started")
        return response
    except Exception:
        raise HTTPException(503,"Reconnect unavailable") from None
    finally:
        _lock.release()


def finish(status):
    response = RedirectResponse("/dashboard#schwab-"+status,status_code=303,headers=HEADERS)
    response.delete_cookie(COOKIE,path="/",secure=True,httponly=True,samesite="lax")
    return response


@router.get("/callback")
def callback(request: Request):
    global _pending
    failed = RedirectResponse("/dashboard#schwab-failed",status_code=303,headers=HEADERS)
    if os.getenv("DASHBOARD_ORIGIN") != ORIGIN or not _lock.acquire(blocking=False):
        return failed
    try:
        flow = _pending
        args = request.query_params
        binding = request.cookies.get(COOKIE,"")
        if flow and args:
            _log.warning("Schwab reconnect: callback received")
        if (not flow or not binding.isascii()
                or not secrets.compare_digest(binding,flow.binding)
                or args.getlist("state") != [flow.context.state]):
            if flow and args:
                _log.warning("Schwab reconnect: browser or state mismatch")
            return failed
        _pending = None
        if (flow.deadline <= time.monotonic() or flow.expiry <= time.time()
                or not ticket_broker.authorized(flow.owner)):
            _log.warning("Schwab reconnect: expired or pairing changed")
            return finish("failed")
        if "error" in args:
            _log.warning("Schwab reconnect: provider declined")
            return finish("cancelled")
        codes = args.getlist("code")
        if len(codes)!=1 or not 0<len(codes[0])<=4096 or not codes[0].isprintable():
            return finish("failed")
        received = CALLBACK+"?"+urlencode({"code":codes[0],"state":flow.context.state})
        schwab_auth.complete_dashboard_login(flow.context,received)
        _log.warning("Schwab reconnect: credential saved")
        return finish("connected")
    except Exception:
        _log.warning("Schwab reconnect: exchange or persistence failed")
        # No provider responses, callback URLs or authorization codes in logs.
        return finish("failed")
    finally:
        _lock.release()
