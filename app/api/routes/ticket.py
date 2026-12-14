"""Narrow, authenticated account and projection boundary for the hosted ticket."""
import os
from threading import BoundedSemaphore
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from app.api.auth import get_current_user
from app.database.repositories.research import owner_key
from app.services import ticket_broker as broker

router = APIRouter(prefix="/dashboard", include_in_schema=False)
_slot = BoundedSemaphore(1)


class Draft(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    ref: str = Field(pattern="^[a-f0-9]{32}$")
    quantity: int = Field(ge=1, le=100)
    cents: int = Field(ge=1, le=100000000)
    duration: Literal["DAY", "GOOD_TILL_CANCEL"]


class Lookup(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    code: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")
    account: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    draft: Draft | None = None


@router.post("/schwab")
async def lookup(request: Request, claims: dict = Depends(get_current_user)):
    if (not os.getenv("DASHBOARD_ORIGIN") or request.headers.get("origin") != os.environ["DASHBOARD_ORIGIN"]
            or request.headers.get("x-dashboard") != "balances"
            or request.headers.get("content-type") != "application/json"):
        raise HTTPException(403)
    try:
        owner = owner_key(claims)
        query = Lookup.model_validate_json(await request.body())
        if query.draft and not query.account or query.code and query.account:
            raise ValueError()
    except ValueError:
        raise HTTPException(422, "Invalid ticket request") from None
    if not _slot.acquire(blocking=False):
        raise HTTPException(429)
    try:
        if query.code and not broker.pair(owner, query.code):
            raise HTTPException(403)
        if not broker.authorized(owner):
            raise HTTPException(403)
        payload = await run_in_threadpool(broker.observe, owner, query.account,
                                          query.draft.model_dump() if query.draft else None)
        return JSONResponse(payload, headers={"Cache-Control": "private, no-store"})
    except HTTPException:
        raise
    except broker.AccountAccessDenied:
        raise HTTPException(502, "schwab_account_access_denied") from None
    except broker.Expired:
        raise HTTPException(409, "Refresh the quote or reconnect the account") from None
    except Exception:
        raise HTTPException(503, "Schwab information unavailable") from None
    finally:
        _slot.release()


@router.get("/holdings")
async def holdings(full: bool = False, claims: dict = Depends(get_current_user)):
    from app.services.position_watch import monitor
    try:
        owner = owner_key(claims)
    except ValueError:
        raise HTTPException(403) from None
    if not broker.authorized(owner):
        raise HTTPException(403)
    return JSONResponse(monitor.status(owner, full), headers={"Cache-Control": "private, no-store"})


@router.post("/holdings")
async def select(request: Request, claims: dict = Depends(get_current_user)):
    from app.services.position_watch import monitor
    import re
    if (not os.getenv("DASHBOARD_ORIGIN") or request.headers.get("origin") != os.environ["DASHBOARD_ORIGIN"]
            or request.headers.get("x-dashboard") != "holdings"
            or request.headers.get("content-type") != "application/json"):
        raise HTTPException(403)
    try:
        owner = owner_key(claims)
        body = await request.json()
        if not isinstance(body, dict) or not (
            (set(body)=={"handle"} and isinstance(body["handle"],str) and re.fullmatch("[a-f0-9]{64}",body["handle"]))
            or (set(body)=={"running"} and type(body["running"]) is bool)
        ):
            raise ValueError()
    except ValueError:
        raise HTTPException(422, "Invalid selection") from None
    if not broker.authorized(owner):
        raise HTTPException(403)
    try:
        result = await monitor.configure(owner, **body)
        return JSONResponse(result, headers={"Cache-Control":"private, no-store"})
    except broker.Expired:
        raise HTTPException(409) from None
    except Exception:
        raise HTTPException(503, "Account selection unavailable") from None


@router.get("/collector")
def collection_status(claims: dict = Depends(get_current_user)):
    from app.services.qqq_research import collector
    try:
        owner = owner_key(claims)
    except ValueError:
        raise HTTPException(403) from None
    if not broker.authorized(owner):
        raise HTTPException(403)
    return JSONResponse(collector.report, headers={"Cache-Control": "private, no-store"})


_lab_slot = BoundedSemaphore(1)


@router.get("/model-lab")
async def model_lab(rank: int = 1, target: int = 50, stop: int = 50,
                    event: bool = False, explain: bool = False, slot: int | None = None,
                    claims: dict = Depends(get_current_user)):
    from app.services import model_lab as lab
    from app.services.qqq_research import collector
    try:
        owner = owner_key(claims)
    except ValueError:
        raise HTTPException(403) from None
    if not broker.authorized(owner):
        raise HTTPException(403)
    if (not 1<=rank<=25 or not 1<=target<=100 or not 1<=stop<=100
            or slot is not None and not 0<slot<2**40):
        raise HTTPException(422)
    if not _lab_slot.acquire(blocking=False):
        raise HTTPException(429)
    try:
        data = await run_in_threadpool(lab.report,collector.root,rank,target,stop,event,slot)
        if explain:
            data["focus"] = await lab.focus(data)
        return JSONResponse(data,headers={"Cache-Control":"private, no-store"})
    except Exception:
        raise HTTPException(503,"Research unavailable") from None
    finally:
        _lab_slot.release()


@router.get("/ai-research")
def ai_dashboard(claims: dict = Depends(get_current_user)):
    from app.services.ai_research import research
    try:
        owner = owner_key(claims)
    except ValueError:
        raise HTTPException(403) from None
    if not broker.authorized(owner):
        raise HTTPException(403)
    try:
        return JSONResponse(research.dashboard(),headers={"Cache-Control":"private, no-store"})
    except Exception:
        raise HTTPException(503,"AI research unavailable") from None
