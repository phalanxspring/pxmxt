"""Public paper dashboard boundary. Run with Uvicorn proxy parsing disabled."""
import asyncio
from contextlib import suppress
import os
from ipaddress import ip_address
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import RedirectResponse, Response

from app.main import app


async def hosted(scope, receive, send):
    if scope["type"] == "lifespan":
        from app.services.position_watch import monitor
        from app.services.qqq_research import collector
        from app.services.ai_research import research as ai_worker
        from app.services.operations import operations
        from app.services import strike_desk, decision_desk, execution_watch
        from app.services import news_intel, qqq_history, qwen_power
        power = asyncio.create_task(qwen_power.heartbeat())
        from app.services import paper_worker, index_futures, flow_stream, session_paper
        experiment = asyncio.create_task(session_paper.run())
        flow = asyncio.create_task(flow_stream.run())
        futures = asyncio.create_task(index_futures.run())
        matching = asyncio.create_task(paper_worker.run())
        historical = asyncio.create_task(qqq_history.run())
        headlines = asyncio.create_task(news_intel.run())
        sampling = asyncio.create_task(execution_watch.run())
        decisions = asyncio.create_task(decision_desk.run())
        strikes = asyncio.create_task(strike_desk.run())
        studies = asyncio.create_task(operations.run())
        worker = asyncio.create_task(monitor.run())
        research = asyncio.create_task(collector.run())
        analysis = asyncio.create_task(ai_worker.run())
        try:
            return await app(scope, receive, send)
        finally:
            power.cancel()
            with suppress(asyncio.CancelledError):
                await power
            experiment.cancel()
            with suppress(asyncio.CancelledError):
                await experiment
            flow.cancel()
            with suppress(asyncio.CancelledError):
                await flow
            futures.cancel()
            with suppress(asyncio.CancelledError):
                await futures
            matching.cancel()
            with suppress(asyncio.CancelledError):
                await matching
            historical.cancel()
            with suppress(asyncio.CancelledError):
                await historical
            headlines.cancel()
            with suppress(asyncio.CancelledError):
                await headlines
            sampling.cancel()
            with suppress(asyncio.CancelledError):
                await sampling
            decisions.cancel()
            with suppress(asyncio.CancelledError):
                await decisions
            strikes.cancel()
            with suppress(asyncio.CancelledError):
                await strikes
            studies.cancel()
            with suppress(asyncio.CancelledError):
                await studies
            analysis.cancel()
            with suppress(asyncio.CancelledError):
                await analysis
            research.cancel()
            with suppress(asyncio.CancelledError):
                await research
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
    if scope["type"] != "http":
        await send({"type": "websocket.close", "code": 1008})
        return
    headers = Headers(scope=scope)
    origin = os.environ["DASHBOARD_ORIGIN"]
    peer = scope.get("client")
    if (not peer or peer[0] != str(ip_address(os.environ["DASHBOARD_TUNNEL_IP"]))
            or not origin.startswith("https://")
            or headers.getlist("host") != [urlsplit(origin).netloc]
            or headers.getlist("x-forwarded-proto") != ["https"]):
        return await Response(status_code=403)(scope, receive, send)
    path = scope["path"]
    if scope["method"] == "POST":
        if path not in {"/dashboard/auth/start", "/dashboard/auth/exchange", "/dashboard/schwab/start", "/dashboard/schwab/manual/start", "/dashboard/schwab/manual/finish", "/dashboard/paper", "/dashboard/schwab", "/dashboard/operations", "/dashboard/qwen-power", "/dashboard/paper-limits", "/dashboard/holdings"}:
            return await Response(status_code=405, headers={"Allow":"GET"})(scope, receive, send)
        if headers.getlist("origin") != [origin]:
            return await Response(status_code=403)(scope, receive, send)
        size = headers.get("content-length", "")
        if not size.isdecimal() or len(size) > 5 or int(size) > 16384 or "transfer-encoding" in headers:
            return await Response(status_code=413)(scope, receive, send)
    elif scope["method"] != "GET":
        return await Response(status_code=405)(scope, receive, send)
    if path == "/":
        return await RedirectResponse("/dashboard", status_code=302)(scope, receive, send)
    if path not in {"/dashboard", "/dashboard/dashboard.css", "/dashboard/dashboard.js",
                    "/dashboard/auth/start", "/dashboard/auth/exchange", "/dashboard/schwab/start", "/dashboard/schwab/manual/start", "/dashboard/schwab/manual/finish", "/dashboard/schwab/callback", "/dashboard/paper", "/dashboard/schwab", "/dashboard/operations", "/dashboard/qwen-power", "/dashboard/paper-limits", "/dashboard/holdings", "/dashboard/qqq-history", "/dashboard/paper-session", "/dashboard/closing-reports", "/dashboard/shadow-scorecard", "/dashboard/paper-lab", "/dashboard/discovery-bars", "/dashboard/instrument", "/dashboard/news-intelligence", "/dashboard/ai-research", "/dashboard/strike-forecast", "/dashboard/decision-desk", "/dashboard/model-lab", "/dashboard/collector", "/dashboard/session", "/dashboard/health",
                    "/health"} and not path.startswith(("/api/v1/alerts", "/api/v1/research/",
                        "/api/v1/market-data/quotes/", "/api/v1/opportunities/", "/api/v1/paper/")):
        return await Response(status_code=404)(scope, receive, send)

    async def private_send(message):
        if message["type"] == "http.response.start":
            out = MutableHeaders(scope=message)
            out["Cache-Control"] = "private, no-store"
            if out.get("content-type", "").startswith("text/event-stream"):
                out["Cache-Control"] += ", no-transform"
            out["Referrer-Policy"] = "no-referrer"
            out["X-Content-Type-Options"] = "nosniff"
            out["X-Frame-Options"] = "DENY"
        await send(message)

    await app({**scope, "scheme": "https", "pxmxt.hosted": True}, receive, private_send)
