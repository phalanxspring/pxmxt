"""Single hosted process, owner-paired simulated orders. Read-only market data."""
import asyncio
from collections import OrderedDict
from threading import Lock
import time

from sqlalchemy import case

from app.services import ticket_broker

_lock = Lock()
_checks = OrderedDict()
ERROR = "INTERNAL ERROR - NO FILL"


def checked(owner, key, reason):
    with _lock:
        _checks[owner, key] = (time.monotonic(), reason)
        _checks.move_to_end((owner, key))
        if len(_checks) > 1024:
            _checks.popitem(last=False)


def latest(owner, key):
    with _lock:
        return _checks.get((owner, key), (float("-inf"), None))


def reason(owner, key):
    at, why = latest(owner, key)
    return why if time.monotonic()-at < 120 else None


def step(session, factory, cursor=0):
    from app.api.routes import paper
    from app.database.models import ResearchSnapshot as Row
    try:
        owner = (ticket_broker.HOME/"ticket-owner").read_text().strip()
    except OSError:
        return cursor
    now = paper.clock()
    if (len(owner)!=64 or not ticket_broker.authorized(owner)
            or not paper.is_market_open(paper.MarketCalendar.NYSE, now)):
        return cursor
    query = paper.outstanding(owner).where(
        Row.payload["day_end"].as_string() > now.isoformat(),
        Row.observed_at <= now,
    ).order_by(case((Row.id > cursor, 0), else_=1), Row.id).limit(64)
    for row in session.scalars(query).all():
        cursor, key = row.id, row.series
        if time.monotonic()-latest(owner,key)[0] < 14:
            continue
        try:
            paper.revisit(owner,session,key,factory)
        except Exception:
            session.rollback()
            checked(owner,key,ERROR)
        break
    return cursor


def tick(cursor):
    from app.api.dependencies import get_opportunity_discovery_factory
    from app.database.connection import SessionLocal
    with SessionLocal() as session:
        return step(session,get_opportunity_discovery_factory(),cursor)


async def run():
    import logging
    cursor = 0
    while True:
        await asyncio.sleep(15)
        try:
            cursor = await asyncio.to_thread(tick,cursor)
        except Exception:
            logging.getLogger(__name__).warning("Paper matching unavailable. Retrying next cycle.")
