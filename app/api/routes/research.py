"""Authenticated read access. Broker credentials and provider selection are server-only."""

from datetime import date, datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import select
from app.database.models import ResearchSnapshot
from app.services import research_log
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


@router.get("/samples/{symbol}")
def samples(symbol: Series, owner: Owner, session: Database, start: date, end: date,
            strategy: Annotated[str | None, Query(pattern=r"^(all_strategies|bull_put|bear_call|bull_call|bear_put|long_call|long_put|short_call|short_put)$")] = None,
            minimum: float = Query(0, ge=0, le=1), extra: float = Query(0, ge=0, le=1000)):
    """Read the latest 2,000 observations within the requested UTC dates."""
    now = datetime.now(timezone.utc)
    if start > end or end.year >= 9999:
        raise HTTPException(422, "Invalid dates")
    first = datetime.combine(start, datetime.min.time(), timezone.utc)
    stop = datetime.combine(end, datetime.min.time(), timezone.utc) + timedelta(days=1)
    cutoff = min(now, stop + research_log.HORIZON + research_log.GRACE)
    stmt = snapshots(owner, research_log.KIND, symbol.upper(), cutoff)
    rows = list(session.scalars(stmt.where(ResearchSnapshot.observed_at >= first).limit(2001)))
    trials = research_log.evaluate(rows[:2000][::-1], stop, now, strategy, minimum, extra if strategy else 0)
    return dict(trials=trials, truncated=len(rows)>2000, samples=len(rows[:2000]))


@router.get("/catalog")
def catalog(owner: Owner, session: Database):
    """Newest archived runs, excluding payloads, account data and future imports."""
    r = ResearchSnapshot
    stmt = select(r.kind, r.series, r.observed_at).where(
        r.owner == owner, r.kind.in_(("assessment", "replay")),
        r.observed_at <= datetime.now(timezone.utc)
    ).order_by(r.observed_at.desc(), r.id.desc()).limit(100)
    seen = set()
    runs = []
    for kind, series, at in session.execute(stmt):
        if (kind, series) not in seen:
            runs.append(dict(kind=kind, series=series, at=at))
            seen.add((kind, series))
    return runs
