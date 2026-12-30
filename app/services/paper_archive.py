"""Read-only observer of the shared paper subscription. No trading callbacks."""
import asyncio
from contextlib import closing
import json
import logging
import math
import os
import shutil
import sqlite3
import time

from app.services.execution_evidence import RETENTION, RESERVE

FILE = "paper-levelone-v1.sqlite"
LOG = logging.getLogger(__name__)


def sample(feed, now):
    """Copy only currently subscribed deltas reconstructed by Feed.receive."""
    names = feed.names
    if len(names) > 32:
        raise ValueError("subscription limit")
    quotes = {}
    missing = {}
    for name in names:
        q = feed.cache.get(name)
        if not q or q.get("delayed") is not False or now < feed.retry:
            missing[name] = "unavailable"
            continue
        stamp = q.get("QUOTE_TIME_MILLIS")
        if type(stamp) is not int or not 0 <= now-stamp/1000 < 1:
            missing[name] = "stale"
            continue
        values = [q.get(k) for k in ("BID_PRICE","ASK_PRICE","BID_SIZE","ASK_SIZE")]
        if (not all(type(v) in (int,float) and math.isfinite(v) and v>0 for v in values)
                or values[0] >= values[1] or min(values[2:]) < 1):
            missing[name] = "invalid"
            continue
        quotes[name] = [stamp/1000, *values]
    return (int(now), now, json.dumps(quotes,allow_nan=False), json.dumps(missing))


def write(root, rows, now):
    if shutil.disk_usage(root).free <= RESERVE:
        return False
    path = root/FILE
    os.close(os.open(path,os.O_CREAT | os.O_WRONLY,0o600))
    with closing(sqlite3.connect(path,timeout=.5)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS seconds(
            at INTEGER PRIMARY KEY, captured REAL, body TEXT, missing TEXT)""")
        db.executemany("INSERT OR IGNORE INTO seconds VALUES(?,?,?,?)",rows)
        db.execute("DELETE FROM seconds WHERE at<?",(int(now)-RETENTION,))
    return True


async def drain(root, pending):
    if not pending:
        return
    batch = tuple(pending)
    pending.clear()
    try:
        if not await asyncio.to_thread(write, root, batch, time.time()):
            LOG.warning("Paper archive skipped at disk reserve")
    except Exception as exc:
        LOG.warning("Paper archive gap (%s)",type(exc).__name__)


async def record(root, feed, enabled):
    previous = None
    pending = []
    try:
        while True:
            now = time.time()
            try:
                if previous != int(now) and enabled(root,now):
                    previous = int(now)
                    pending.append(sample(feed,now))
                    if len(pending)>=10:
                        await drain(root,pending)
            except Exception as exc:
                LOG.warning("Paper sample unavailable (%s)",type(exc).__name__)
            await asyncio.sleep(max(.05,1-time.time()%1))
    finally:
        await drain(root,pending)
