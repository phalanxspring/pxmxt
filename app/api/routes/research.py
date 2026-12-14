"""Authenticated read access. Broker credentials and provider selection are server-only."""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from app.analytics.context import MarketContext
from app.database.repositories.research import snapshots
from app.api.auth import get_current_user
from app.api.dependencies import get_db_session
from app.database.repositories.research import owner_key
from app.services.dashboard_risk import RiskView
from app.services.assessments import Assessment
from app.services.holdings import AccountSnapshot, account_at

router = APIRouter(prefix="/api/v1/research", tags=["research"])


def principal(claims: dict = Depends(get_current_user)) -> str:
    try:
        return owner_key(claims)
    except ValueError:
        raise HTTPException(status_code=403, detail="Invalid research principal") from None


Owner = Annotated[str, Depends(principal)]
Database = Annotated[Session, Depends(get_db_session)]
Series = Annotated[str, Path(pattern=r"^[a-zA-Z0-9_.-]{1,64}$")]


@router.get("/accounts/{alias}", response_model=AccountSnapshot)
def account(alias: Series, owner: Owner, session: Database):
    """Latest imported observation. Does not query a live broker."""
    snapshot = account_at(session, owner, alias, datetime.now(timezone.utc))
    if snapshot is None:
        raise HTTPException(status_code=404, detail="No account observation")
    return snapshot


def _latest(session, owner, kind, series):
    row = session.scalar(snapshots(owner, kind, series, datetime.now(timezone.utc)).limit(1))
    if row is None:
        raise HTTPException(status_code=404, detail="No research observation")
    return row


@router.get("/context/{symbol}", response_model=MarketContext)
def context(symbol: Series, owner: Owner, session: Database):
    """Latest archived analysis. Check as_of and calendar coverage before use."""
    return _latest(session, owner, "context", symbol.upper()).payload


@router.get("/replays/{run}")
def performance(run: Series, owner: Owner, session: Database):
    """Offline diagnostics for caller-supplied forecasts, excluding individual trades."""
    row = _latest(session, owner, "replay", run)
    return {"as_of": row.observed_at, **{
        k: row.payload[k] for k in (
            "symbol", "costs", "overall", "windows", "forecast_origin", "universe_verified"
        )
    }}


@router.get("/assessments/{run}", response_model=Assessment)
def assessment(run: Series, owner: Owner, session: Database):
    """Archived comparison only. Never triggers inference or execution."""
    return _latest(session, owner, "assessment", run).payload


@router.get("/accounts/{alias}/risk", response_model=RiskView)
def risk(alias: Series, owner: Owner, session: Database):
    """Archived evidence only for the latest visible account observation."""
    now = datetime.now(timezone.utc)
    account_row = session.scalar(snapshots(owner, "account", alias, now).limit(1))
    risk_row = session.scalar(snapshots(owner, "risk", alias, now).limit(1))
    if account_row is None or risk_row is None:
        raise HTTPException(status_code=404, detail="No matching portfolio assessment")
    view = RiskView.model_validate(risk_row.payload)
    if view.account_at != account_row.observed_at or view.evaluated_at != risk_row.observed_at:
        raise HTTPException(status_code=404, detail="No matching portfolio assessment")
    return view
