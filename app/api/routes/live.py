"""Bounded server-sent discovery snapshots over authenticated fetch."""
import asyncio
import json
import time
from datetime import datetime
from uuid import uuid4
from threading import BoundedSemaphore
from typing import Annotated, Callable

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.services import live_analysis
from app.services.session_preview import SessionPreviewService
from app.api.auth import get_current_user
from app.api.dependencies import get_opportunity_discovery_factory
from app.api.routes.opportunities import discover_all, discover_opportunities, discover_single_legs
from app.schemas.opportunity_requests import AllDiscoveryRequest, OpportunityDiscoveryRequest, SingleDiscoveryRequest

router = APIRouter(prefix="/api/v1/opportunities/live", tags=["opportunities"])
Symbol = Annotated[str, Path(pattern=r"^[A-Z0-9][A-Z0-9._-]{0,31}$")]
User = Annotated[dict, Depends(get_current_user)]
Factory = Annotated[Callable, Depends(get_opportunity_discovery_factory)]
INTERVAL = 8
BATCH = 6
_slots = BoundedSemaphore(6)


def _event(payload):
    return "data: " + json.dumps(payload, allow_nan=False, separators=(",", ":")) + "\n\n"


def _lifetime(result):
    """Earliest remaining freshness budget across the displayed snapshot."""
    q = result.quality
    remaining = [20, q.max_chain_age_seconds - q.chain_age_seconds,
                 q.max_underlying_age_seconds - q.underlying_age_seconds]
    for row in result.opportunities:
        spread = getattr(row, "opportunity", None)
        quotes = (spread.long_quote, spread.short_quote) if spread else (row,)
        for quote in quotes:
            age = (result.evaluated_at - quote.quote_timestamp).total_seconds()
            remaining.append(q.effective_max_quote_age_seconds - age)
    return max(0, min(remaining))


async def _events(connection, expires, scan, symbol, params, factory, with_analysis=False, allow_preview=False):
    if not _slots.acquire(blocking=False):
        yield _event({"status": 429})
        return
    try:
        previous = ()
        was_preview = False
        delay = INTERVAL
        for index in range(BATCH):
            if index:
                await asyncio.sleep(delay)
            if await connection.is_disconnected():
                return
            if time.time() >= expires:
                yield _event({"status": 401})
                return
            try:
                # The existing scan semaphore is held only during a single provider read and ranking.
                preview_service = None

                def preview_factory():
                    nonlocal preview_service
                    preview_service = SessionPreviewService(factory())
                    return preview_service

                result = await run_in_threadpool(scan, symbol, params,
                                                 preview_factory if allow_preview else factory)
            except HTTPException as exc:
                yield _event({"status": exc.status_code, "detail": exc.detail,
                              "headers": exc.headers or {}})
                return
            if await connection.is_disconnected():
                return
            if time.time() >= expires:
                yield _event({"status": 401})
                return
            preview = preview_service.preview if preview_service else None
            if was_preview != (preview is not None):
                previous = ()
            was_preview = preview is not None
            # A preview has a display lifetime only. Its quotes remain stale.
            lifetime = 60 if preview is not None else _lifetime(result)
            refresh = INTERVAL
            if preview is not None and preview["next_open"]:
                until_open = datetime.fromisoformat(preview["next_open"])-result.evaluated_at
                refresh = min(45, until_open.total_seconds()+1)
            frame = dict(status=200, snapshot=result.model_dump(mode="json"),
                         valid_for=min(lifetime, expires-time.time()))
            if preview is not None:
                frame["session_preview"] = preview
            if preview_service and preview_service.older_quotes:
                frame["older_quotes"] = preview_service.older_quotes
            loop = asyncio.get_running_loop()
            started = loop.time()
            deadline = min(expires, result.evaluated_at.timestamp()+lifetime)
            if with_analysis:
                frame.update(snapshot_id=uuid4().hex,
                             analyzing=bool(result.opportunities and deadline > time.time()))
            yield _event(frame)
            rows = ()
            if frame.get("analyzing"):
                # Spend only the idle time between scans. Optional inference must
                # never turn a valid market-data refresh into a stream failure.
                review = None
                try:
                    rows = live_analysis.evidence(result)
                    budget = min(4.5, deadline-time.time())
                    if preview and preview["next_open"]:
                        budget = min(budget, refresh)
                    if budget > 0:
                        review = await asyncio.wait_for(live_analysis.analyze(rows, previous, stale=was_preview), budget)
                except Exception:
                    if rows:
                        review = live_analysis.summary(rows, previous, reason="unavailable")
                if await connection.is_disconnected():
                    return
                if time.time() < deadline:
                    yield _event(dict(status=200, snapshot_id=frame["snapshot_id"],
                                      analysis=review or {"source": "unavailable"}))
            previous = rows
            delay = max(0, refresh-(loop.time()-started))
            if preview is not None and preview["next_open"]:
                yield _event(dict(status=204, resume_after_ms=round(delay*1000)))
                return
        end = {"status": 204}
        if with_analysis:
            end["resume_after_ms"] = round(delay*1000)
        yield _event(end)
    finally:
        _slots.release()


def _stream(connection, user, scan, symbol, params, factory):
    expiry = user.get("exp")
    if type(expiry) not in (int, float) or not time.time() < expiry < float("inf"):
        raise HTTPException(401, "Sign in again")
    return StreamingResponse(
        _events(connection, expiry, scan, symbol, params, factory,
                connection.headers.get("x-discovery-analysis") == "qwen",
                connection.headers.get("x-session-preview") == "include"),
        media_type="text/event-stream",
        headers={"Cache-Control": "private, no-store, no-transform", "X-Accel-Buffering": "no"},
    )


@router.get("/{symbol}", response_class=StreamingResponse)
async def verticals(connection: Request, symbol: Symbol, user: User, factory: Factory,
                    params: Annotated[OpportunityDiscoveryRequest, Query()]):
    return _stream(connection, user, discover_opportunities, symbol, params, factory)


@router.get("/standalone/{symbol}", response_class=StreamingResponse)
async def singles(connection: Request, symbol: Symbol, user: User, factory: Factory,
                  params: Annotated[SingleDiscoveryRequest, Query()]):
    return _stream(connection, user, discover_single_legs, symbol, params, factory)


@router.get("/all/{symbol}", response_class=StreamingResponse)
async def all_strategies(connection: Request, symbol: Symbol, user: User, factory: Factory,
                         params: Annotated[AllDiscoveryRequest, Query()]):
    return _stream(connection, user, discover_all, symbol, params, factory)
