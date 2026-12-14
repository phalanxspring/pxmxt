"""Bounded server-sent discovery snapshots over authenticated fetch."""
import asyncio
import json
import time
from threading import BoundedSemaphore
from typing import Annotated, Callable

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.api.auth import get_current_user
from app.api.dependencies import get_opportunity_discovery_factory
from app.api.routes.opportunities import discover_opportunities, discover_single_legs
from app.schemas.opportunity_requests import OpportunityDiscoveryRequest, SingleDiscoveryRequest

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


async def _events(connection, expires, scan, symbol, params, factory):
    if not _slots.acquire(blocking=False):
        yield _event({"status": 429})
        return
    try:
        for index in range(BATCH):
            if index:
                await asyncio.sleep(INTERVAL)
            if await connection.is_disconnected():
                return
            if time.time() >= expires:
                yield _event({"status": 401})
                return
            try:
                # The existing scan semaphore is held only during a single provider read and ranking.
                result = await run_in_threadpool(scan, symbol, params, factory)
            except HTTPException as exc:
                yield _event({"status": exc.status_code, "detail": exc.detail,
                              "headers": exc.headers or {}})
                return
            if await connection.is_disconnected():
                return
            if time.time() >= expires:
                yield _event({"status": 401})
                return
            yield _event({"status": 200, "snapshot": result.model_dump(mode="json"),
                          "valid_for": min(_lifetime(result), expires-time.time())})
        yield _event({"status": 204})
    finally:
        _slots.release()


def _stream(connection, user, scan, symbol, params, factory):
    expiry = user.get("exp")
    if type(expiry) not in (int, float) or not time.time() < expiry < float("inf"):
        raise HTTPException(401, "Sign in again")
    return StreamingResponse(
        _events(connection, expiry, scan, symbol, params, factory),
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
