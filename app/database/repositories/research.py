"""Immutable research snapshots. Only trusted application code supplies payloads."""

from datetime import datetime
from hashlib import sha256
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import ResearchSnapshot
from app.monitoring.time import normalize_utc_timestamp


def owner_key(claims: dict) -> str:
    """Bind a namespace to the authenticated issuer and subject."""
    parts = [claims.get("iss"), claims.get("sub")]
    if any(not isinstance(v, str) or not v.strip() for v in parts):
        raise ValueError("Missing authenticated principal")
    return sha256(json.dumps(parts, ensure_ascii=True).encode()).hexdigest()


def snapshots(owner: str, kind: str, series: str, as_of: datetime):
    return select(ResearchSnapshot).where(
        ResearchSnapshot.owner == owner,
        ResearchSnapshot.kind == kind,
        ResearchSnapshot.series == series,
        ResearchSnapshot.observed_at <= normalize_utc_timestamp(as_of),
    ).order_by(ResearchSnapshot.observed_at.desc())


def record(session: Session, owner: str, kind: str, series: str,
           observed_at: datetime, payload: dict) -> ResearchSnapshot:
    """Caller owns the transaction. Never overwrite conflicting evidence."""
    if len(owner) != 64 or not series.strip() or len(series) > 100:
        raise ValueError("Invalid snapshot key")
    encoded = json.dumps(payload, allow_nan=False, sort_keys=True, separators=(",", ":"))
    if len(encoded) > 4_000_000:
        raise ValueError("Snapshot exceeds storage limit")
    at = normalize_utc_timestamp(observed_at)
    previous = session.scalar(snapshots(owner, kind, series, at).limit(1))
    if previous and previous.observed_at == at:
        if previous.payload != payload:
            raise ValueError("Conflicting snapshot at the same instant")
        return previous
    row = ResearchSnapshot(owner=owner, kind=kind, series=series, observed_at=at,
                           payload=json.loads(encoded))
    session.add(row)
    session.flush()
    return row
