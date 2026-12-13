"""Public dashboard assets. Private data requires the existing bearer dependency."""
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse

from app.api.auth import get_current_user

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
def dashboard():
    return FileResponse(WEB / "index.html", headers=HEADERS)


@router.get("/session", dependencies=[Depends(get_current_user)])
def session():
    return Response(status_code=204, headers=HEADERS)


@router.get("/{asset}")
def asset_file(asset: str):
    if asset not in {"dashboard.js", "dashboard.css"}:
        raise HTTPException(status_code=404)
    return FileResponse(WEB / asset, headers=HEADERS)
