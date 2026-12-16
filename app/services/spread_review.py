"""Owner-approved, advisory QQQ call spread checks. No model prose enters prompts."""
from datetime import datetime, timezone
from math import isfinite

from sqlalchemy import select

from app.database import connection
from app.database.models import ResearchSnapshot as Snapshot


def enabled(owner):
    with connection.SessionLocal() as db:
        # A later correction supersedes the earlier report, including its consent.
        rows = db.execute(select(Snapshot.series, Snapshot.payload).where(
            Snapshot.owner == owner, Snapshot.kind == "paper_outcome",
            Snapshot.observed_at <= datetime.now(timezone.utc)
        ).order_by(Snapshot.observed_at.desc()).limit(100))
        latest = {}
        for key, payload in rows:
            latest.setdefault(key, payload)
    return {p.get("result") for p in latest.values()
            if p.get("review", {}).get("check") == "qqq_bear_call_cushion_v1"
            and p.get("source") == "user_reported"} >= {"max_profit", "max_loss"}


def cushions(details, candidates, current, previous):
    at, spot = current
    if not isfinite(spot) or spot <= 0:
        return []
    move = seconds = None
    if previous:
        elapsed = (at - previous[0]).total_seconds()
        if 1 <= elapsed <= 60 and isfinite(previous[1]) and previous[1] > 0:
            move, seconds = round(spot - previous[1], 3), round(elapsed, 1)
    checks = []
    for row, detail in zip(candidates, details):
        if row.strategy != "bear_call":
            continue
        short = next(leg["strike"] for leg in detail["legs"] if leg["side"] < 0)
        checks.append([row.rank, round(short - spot, 3), move, seconds])
    return checks
