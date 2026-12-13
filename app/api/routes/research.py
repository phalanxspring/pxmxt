"""Authenticated read access. Broker credentials and provider selection are server-only."""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.api.dependencies import get_db_session
from app.database.repositories.research import owner_key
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
