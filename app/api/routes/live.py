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

from app.database.repositories.research import owner_key
from app.analytics import management,entry_window
from app.services import pop_history, qqq_guard, news_intel, entry_study
import sqlite3
from app.services import ticket_broker, research_log, live_analysis, discovery_context, discovery_news, option_depth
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


async def _events(connection, expires, scan, symbol, params, factory, with_analysis=False, allow_preview=False, include_context=False, journal=None, ticket_owner=None, history_owner=None):
    if not _slots.acquire(blocking=False):
        yield _event({"status": 429})
        return
    depth = option_depth.Depth()
    try:
        previous = ()
        prior_spot = approved = None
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
                if ticket_owner and include_context and symbol=="QQQ":
                    from app.services import index_futures
                    index_futures.request()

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
            if ticket_owner and preview is None and deadline > time.time():
                frame["ticket_refs"] = ticket_broker.register(ticket_owner, result, deadline)
                if preview_service and hasattr(preview_service, "review_chain"):
                    from app.api.routes.paper import match_scanned_chain
                    try:
                        await run_in_threadpool(match_scanned_chain, ticket_owner, preview_service.review_chain)
                    except Exception:
                        # An unavailable simulator must not break Discovery.
                        frame["paper_check_unavailable"] = True
            if preview is not None or not result.opportunities:
                await depth.close()
            context = None
            if include_context and preview_service and result.opportunities:
                try:
                    details = await run_in_threadpool(discovery_context.describe,
                        preview_service.review_chain, result, params)
                    style = getattr(connection,"headers",{}).get("x-management-style","Low maintenance")
                    if style not in management.STYLES:
                        style = "Low maintenance"
                    if preview is None and deadline>time.time():
                        try:
                            await run_in_threadpool(entry_window.attach,details,result,params,
                                getattr(connection,"headers",{}).get("x-entry-floor","20"))
                        except (ArithmeticError,ValueError,KeyError,TypeError,AttributeError):
                            frame["window_unavailable"] = True
                    if preview is None and symbol=="QQQ":
                        try:
                            await run_in_threadpool(management.attach,details,result,params,style)
                        except (ArithmeticError,ValueError,KeyError,TypeError,AttributeError):
                            for d in details:
                                d.pop("management",None)
                        if deadline>time.time() and history_owner:
                            try:
                                await run_in_threadpool(pop_history.live,details,result,params,history_owner)
                            except (OSError,sqlite3.Error,ValueError,KeyError,TypeError,AttributeError,ArithmeticError):
                                frame["history_unavailable"] = True
                    if preview is None and symbol=="QQQ":
                        try:
                            public = await run_in_threadpool(news_intel.brief,pop_history.ROOT,
                                                             result.evaluated_at.timestamp())
                            if public:
                                for d,r in zip(details,live_analysis.evidence(result)):
                                    d["news_risk"] = news_intel.exposure(public,r.strategy)
                                frame["news_summary"] = public
                            entries = [(d,r.strategy,r.net_pop,d["legs"]) for d,r in
                                       zip(details,live_analysis.evidence(result),strict=True)]
                            await run_in_threadpool(qqq_guard.attach,pop_history.ROOT,
                                result.quality.underlying_observation.observed_at,result.underlying_price,entries)
                        except qqq_guard.ERRORS:
                            frame["review_unavailable"] = True
                    if ticket_owner and symbol=="QQQ" and preview is None and deadline>time.time():
                        try:
                            await run_in_threadpool(entry_study.attach,pop_history.ROOT,details,result,params)
                        except (ArithmeticError,ValueError,KeyError,TypeError,AttributeError,sqlite3.Error,OSError):
                            frame["entry_unavailable"] = True
                    if with_analysis:
                        candidates = live_analysis.evidence(result)
                        names = {name for row in candidates for name in row.contracts}
                        books = {} if preview is not None else depth.sample(names, result.evaluated_at)
                        trades = {}
                        if preview is None:
                            try:
                                trades = await asyncio.to_thread(option_depth.signed_trades,names,result.evaluated_at)
                            except (OSError,ValueError,KeyError,TypeError,AttributeError):
                                pass
                        context = discovery_context.enrich(details,candidates,books,trades,[])
                        if preview is None and ticket_owner and symbol in ("QQQ","NDX") and params.quantity==1:
                            from app.services import fill_history, session_paper
                            fills=await asyncio.to_thread(fill_history.discovery,
                                session_paper.ROOT/session_paper.FILE,symbol,result.evaluated_at,details,candidates)
                            if fills:
                                context["execution_history"]=fills
                            if symbol=="QQQ":
                                from app.services import managed_study
                                memory=await asyncio.to_thread(managed_study.discovery,session_paper.ROOT,
                                    result.evaluated_at,result.underlying_price,details,candidates)
                                if memory:
                                    context["matched_prior"]=memory
                        if preview is None and symbol=="QQQ":
                            entries = [entry_study.brief(d) for d in details]
                            if len(entries)==len(candidates) and any(entries):
                                context["entry_profit"]=entries
                            if frame.get("news_summary"):
                                context["public_news"] = news_intel.prompt(frame["news_summary"])
                            context["checks"] = [qqq_guard.brief(d["guard"]) for d in details if "guard" in d]
                            if len(context["checks"])!=len(candidates):
                                context["checks"] = []
                        if preview is None and symbol == "QQQ" and ticket_owner and context:
                            try:
                                from app.services import spread_review
                                current = (result.quality.underlying_observation.observed_at,
                                           result.underlying_price)
                                if approved is None:
                                    approved = await run_in_threadpool(spread_review.enabled, ticket_owner)
                                if approved:
                                    checks = spread_review.cushions(details, candidates, current, prior_spot)
                                    if checks:
                                        context["cushions"] = checks
                                prior_spot = current
                            except Exception:
                                frame["review_unavailable"] = True
                        if any(d.get("stability") for d in details):
                            context["stability"] = [pop_history.brief(d.get("stability")) for d in details]
                        if any(d.get("management") for d in details):
                            context.update(management.briefing(details,style))
                    frame["details"] = details
                except Exception:
                    context = None
            if ticket_owner and include_context and symbol=="QQQ" and preview is None:
                from app.services import session_risk
                try:
                    risk = await asyncio.wait_for(asyncio.to_thread(
                        session_risk.describe,result.evaluated_at,result.underlying_price),.2)
                except Exception:
                    risk = None
                futures = index_futures.context(time.time())
                from app.services import flow_stream
                for key,value in (("order_flow",flow_stream.context(time.time())),("index_futures",futures),("session_risk",risk)):
                    if value:
                        frame[key] = value
                        if context is not None:
                            context[key] = value
            if include_context and time.time() >= expires:
                yield _event({"status":401})
                return
            if with_analysis:
                frame.update(snapshot_id=uuid4().hex,
                             analyzing=bool(result.opportunities and deadline > time.time()))
            if preview is None and include_context:
                frame["valid_for"] = max(0,min(frame["valid_for"],deadline-time.time()))
            yield _event(frame)
            rows = ()
            if frame.get("analyzing"):
                # Spend only the idle time between scans. Optional inference must
                # never turn a valid market-data refresh into a stream failure.
                review = None
                news = []
                try:
                    rows = live_analysis.evidence(result)
                    if context is not None and min(refresh,deadline-time.time())>2:
                        news = await discovery_news.headlines(symbol,result.evaluated_at)
                        context["headlines"] = [x["title"] for x in news]
                    if context and "order_flow" in context and time.time()-context["order_flow"]["at"]>15:
                        context.pop("order_flow")
                    if context and "index_futures" in context:
                        quotes = context["index_futures"]
                        if any(time.time()-quotes[r]["at"]>15 for r in ("/NQ","/ES") if r in quotes):
                            context.pop("index_futures")
                    if context and ticket_owner and symbol=="QQQ" and not was_preview and context.get("order_flow"):
                        from app.services import flow_context
                        matched=await asyncio.to_thread(flow_context.evidence,pop_history.ROOT,time.time(),context["order_flow"])
                        if matched and 0<=time.time()-matched["at"]<=15:
                            context["qqq_analogues"]=flow_context.caution(matched)
                    budget = min(6.5 if context else 4.5, deadline-time.time())
                    if refresh > 0:
                        budget = min(budget, refresh-(loop.time()-started))
                    if budget > 0:
                        review = await asyncio.wait_for(live_analysis.analyze(
                            rows, previous, stale=was_preview, context=context), budget)
                except Exception:
                    if rows:
                        review = live_analysis.summary(rows, previous, reason="unavailable")
                if (ticket_owner and symbol=="QQQ" and not was_preview and context
                        and context.get("matched_prior") and review and review.get("source")=="qwen"):
                    from app.services import managed_status
                    await asyncio.to_thread(managed_status.record,session_paper.ROOT,
                                            "discovery",context["matched_prior"])
                if symbol=="QQQ" and not was_preview and review and "support" not in review:
                    review["withheld"] = "Qwen risk review unavailable"
                if context is not None and review:
                    review["news"] = news
                    review["context_used"] = review["source"]=="qwen"
                if await connection.is_disconnected():
                    return
                if time.time() < deadline:
                    if journal and rows and frame.get("details"):
                        try:
                            await run_in_threadpool(research_log.archive, journal, symbol,
                                result.evaluated_at, was_preview, rows, frame["details"], review, params.quantity)
                        except Exception:
                            if review:
                                review["archive_unavailable"] = True
                    if time.time() >= deadline:
                        yield _event({"status": 204, "resume_after_ms": 8000})
                        return
                    # Keep the existing archive and unpaired API contract unchanged.
                    if ticket_owner and include_context and review and review["source"] == "qwen":
                        review = dict(review, inputs=live_analysis.model_inputs(
                            rows, {(r.strategy, r.contracts): r for r in previous}, context))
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
        await depth.close()


def _stream(connection, user, scan, symbol, params, factory):
    expiry = user.get("exp")
    if type(expiry) not in (int, float) or not time.time() < expiry < float("inf"):
        raise HTTPException(401, "Sign in again")
    history_owner = None
    ticket_owner = None
    if connection.headers.get("x-ticket-details") == "include":
        try:
            principal = owner_key(user)
            history_owner = principal
            if ticket_broker.authorized(principal):
                ticket_owner = principal
        except ValueError:
            pass
    journal = None
    if connection.headers.get("x-research-samples") == "include":
        try:
            journal = owner_key(user)
        except ValueError:
            raise HTTPException(403, "Invalid research principal") from None
    return StreamingResponse(
        _events(connection, expiry, scan, symbol, params, factory,
                connection.headers.get("x-discovery-analysis") == "qwen",
                connection.headers.get("x-session-preview") == "include",
                connection.headers.get("x-discovery-details") == "include", journal, ticket_owner, history_owner),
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
