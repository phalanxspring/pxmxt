"""Public dashboard assets. Private data requires the existing bearer dependency."""
import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse

from app.api.auth import get_current_user
from app.services.dashboard_health import connections
from app.web.bundle import render
from app.market_calendar import MarketCalendar, MarketCalendarError, get_market_session
from app.market_time import exchange_date
from app.services.session_preview import session_window

router = APIRouter(prefix="/dashboard", include_in_schema=False)
WEB = Path(__file__).resolve().parents[2] / "web"
HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "form-action 'none'; base-uri 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


@router.get("")
def dashboard(request: Request):
    if request.scope.get("pxmxt.hosted"):
        page = (WEB / "index.html").read_text(encoding="utf-8")
        start = page.index('<form id="login"')
        end = page.index('</form>', start)
        login = ('<form id="login" autocomplete="off">'
                 '<button type="button" id="signin">PK LOGIN</button>')
        return Response(page[:start] + login + page[end:], media_type="text/html", headers=HEADERS)
    return FileResponse(WEB / "index.html", headers=HEADERS)


def market_headers(at):
    """Use the preview calendar and a relative deadline independent of browser timezone."""
    _, opening = session_window(at)
    boundary = opening or get_market_session(MarketCalendar.NYSE, exchange_date(at)).market_close
    return {
        "X-Discovery-Session": "closed" if opening else "open",
        "X-Discovery-Transition-Ms": str(max(1, round((boundary-at).total_seconds()*1000))),
    }


@router.get("/session", dependencies=[Depends(get_current_user)])
def session():
    try:
        schedule = market_headers(datetime.now(timezone.utc))
    except MarketCalendarError:
        # Calendar outages must not prevent authentication.
        schedule = {}
    schedule["X-Short-Research"] = "enabled" if os.getenv("ALLOW_SHORT_OPTION_RESEARCH") == "true" else "disabled"
    return Response(status_code=204, headers={**HEADERS, **schedule})


@router.get("/health", dependencies=[Depends(get_current_user)])
async def dashboard_health():
    return JSONResponse(await connections(), headers=HEADERS)


@router.get("/{asset}")
def asset_file(asset: str):
    if asset not in {"dashboard.js", "dashboard.css"}:
        raise HTTPException(status_code=404)
    media = "text/javascript" if asset.endswith(".js") else "text/css"
    return Response(render(asset), media_type=media, headers=HEADERS)
