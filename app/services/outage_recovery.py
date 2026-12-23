"""Bounded price-only recovery. Never manufacture quotes, option chains or reviews."""
from contextlib import closing
from datetime import date, datetime, timezone
from math import isfinite
import os
import sqlite3

from app.services import qqq_history as history, economy, market_snapshots as snapshots

FILE = "price-recovery-dec22-23.sqlite"
FIRST = date(2026,12,22)
LAST = date(2026,12,23)
STOP = date(2026,12,31)


def ledger(root):
    path = root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    db = sqlite3.connect(path,timeout=2)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS attempts(symbol TEXT, attempt INTEGER, at REAL,
            state TEXT, n INTEGER, PRIMARY KEY(symbol,attempt));
        CREATE TABLE IF NOT EXISTS bars(symbol TEXT, slot INTEGER, phase TEXT, received REAL,
            open REAL, high REAL, low REAL, close REAL, volume INTEGER,
            PRIMARY KEY(symbol,slot));
    """)
    return db


def missing(root,now):
    with snapshots.read(root) as source:
        return {slot for slot, in source.execute("""SELECT DISTINCT slot FROM quotes
            WHERE day BETWEEN ? AND ? AND state IN ('SchwabAuthError','SchwabTokenRecoveryError')
            AND slot+300<=?""",(str(FIRST),str(LAST),now))}


def fetch(symbol):
    from app.data.providers.schwab import SchwabMarketDataProvider
    from app.data.providers.schwab_auth import get_schwab_client
    return SchwabMarketDataProvider(get_schwab_client()).outage_history(symbol)


def save(root,db,symbol,bars,slots,t,daily):
    records = []
    regular = []
    session = history.days(FIRST)[FIRST]
    for b in bars:
        key = snapshots.window(b.timestamp)
        if not key or key[2] not in slots or b.timestamp.timestamp()!=key[2]:
            continue
        values = b.open,b.high,b.low,b.close,b.volume
        if not all(isfinite(x) and x>0 for x in values):
            continue
        records.append((symbol,key[2],key[1],t,*values))
        if key[:2]==(str(FIRST),"Regular"):
            regular.append(b)
    with db:
        db.executemany("INSERT OR IGNORE INTO bars VALUES(?,?,?,?,?,?,?,?,?)",records)
    # Only complete regular grids enter the existing historical ledgers. Stock
    # membership after Dec 18 is unknown, so keep those bars in recovery only.
    if symbol in history.SYMBOLS or symbol in economy.model.ETFS:
        prices = daily(symbol,FIRST,FIRST) if symbol in history.SYMBOLS else []
        if prices and len(prices)==1 and prices[0].volume>0 and isfinite(prices[0].close):
            with closing(economy.ledger(root)) as econ,econ:
                econ.execute("INSERT OR IGNORE INTO daily VALUES(?,?,?,?)",
                             (symbol,str(FIRST),t,prices[0].close))
        state,_ = history.normalize(session,regular,prices[0] if prices else None,symbol=="QQQ")
        if state=="complete":
            factory = history.ledger if symbol in history.SYMBOLS else economy.ledger
            with closing(factory(root)) as dest:
                if not dest.execute("SELECT 1 FROM sessions WHERE symbol=? AND day=?",
                                    (symbol,str(FIRST))).fetchone():
                    history.download(dest,symbol,{FIRST:session},t,lambda *_:(regular,prices))
    return len(records)


def step(root,now,lookup=fetch,daily=economy.daily_lookup):
    from app.data.providers.schwab_auth_state import SchwabAuthError
    if now.date()>STOP or now.date()<LAST or not (root/snapshots.FILE).exists():
        return 86400
    t = now.timestamp()
    if t%300<35 or t%300>290:
        return 10
    # Wait for an actual successful two-batch poll after the outage.
    with snapshots.read(root) as source:
        ok = source.execute("""SELECT slot FROM quotes WHERE day>=? AND state='received'
                AND fresh>0 AND received>=? GROUP BY slot HAVING count(*)=2 LIMIT 1""",
                (str(LAST),t-900)).fetchone()
    if not ok:
        return 45
    with closing(ledger(root)) as db:
        previous = {s:(a,state,at) for s,a,state,at in db.execute(
            "SELECT symbol,attempt,state,at FROM attempts ORDER BY attempt")}
        name = next((s for s in snapshots.BASKET if s not in previous),None)
        if not name:
            name = next((s for s,(a,state,at) in previous.items()
                         if a<2 and state!="saved" and t-at>=600),None)
        if not name:
            return 3600
        slots = missing(root,t)
        if not slots:
            return 3600
        attempt = previous[name][0]+1 if name in previous else 1
        with db:
            db.execute("INSERT INTO attempts VALUES(?,?,?,'started',0)",(name,attempt,t))
        try:
            n = save(root,db,name,lookup(name),slots,t,daily)
            state = "saved" if n else "empty"
        except Exception as exc:
            state,n = type(exc).__name__,0
            if isinstance(exc,SchwabAuthError):
                with db:
                    db.execute("UPDATE attempts SET state=? WHERE symbol=? AND attempt=?",
                               (state,name,attempt))
                return 900
        with db:
            db.execute("UPDATE attempts SET state=?,n=? WHERE symbol=? AND attempt=?",
                       (state,n,name,attempt))
    return 3
