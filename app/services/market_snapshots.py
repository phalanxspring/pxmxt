"""Five-minute sampled equity quotes, independent of sign-in and inference."""
from contextlib import closing
from datetime import datetime, timedelta
import json
from math import isfinite
import os
import sqlite3
import time

from app.analytics.economy import UNIVERSE, ETFS
from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import EXCHANGE_TIMEZONE
from app.services.qqq_history import SYMBOLS, encode

FILE = "market-snapshots-v1.sqlite"
BASKET = SYMBOLS + UNIVERSE
BATCHES = (BASKET[:80], BASKET[80:])
PERIOD = 300


def window(now,extended=False):
    if now.utcoffset() is None:
        raise ValueError("Aware time required")
    local = now.astimezone(EXCHANGE_TIMEZONE)
    if extended and (local.hour>=20 or local.hour<4):
        day = local.date()+timedelta(days=int(local.hour>=20))
        if get_market_session(MarketCalendar.NYSE,day):
            return str(day),"Overnight",int(now.timestamp())//PERIOD*PERIOD
        return None
    session = get_market_session(MarketCalendar.NYSE,local.date())
    if not session or not 4<=local.hour<20:
        return None
    phase = ("Premarket" if now<session.market_open else
             "Regular" if now<session.market_close else "After hours")
    return str(local.date()),phase,int(now.timestamp())//PERIOD*PERIOD


def ledger(root):
    path = root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    db = sqlite3.connect(path,timeout=2)
    db.execute("""CREATE TABLE IF NOT EXISTS quotes(
        day TEXT,phase TEXT,slot INTEGER,batch INTEGER,state TEXT,received REAL,
        fresh INTEGER,stale INTEGER,body TEXT,PRIMARY KEY(slot,batch))""")
    db.execute("CREATE INDEX IF NOT EXISTS by_day ON quotes(day,phase,slot)")
    return db


def fetch(names):
    from app.data.providers.schwab import SchwabMarketDataProvider
    from app.data.providers.schwab_auth import get_schwab_client
    from app.data.providers.schwab_auth_state import require_usable_client
    from app.data.providers.schwab_concurrency import schwab_request_lock
    if names not in BATCHES:
        raise ValueError("Unexpected basket")
    client = get_schwab_client()
    with schwab_request_lock():
        require_usable_client(client)
        return SchwabMarketDataProvider._json_response(client.get_quotes(names))


def number(x):
    if type(x) in (int,float) and 0<=x<1e16 and isfinite(x):
        return x
    return None


def clean(item,symbol,received,slot):
    if not isinstance(item,dict) or item.get("symbol")!=symbol:
        return None
    q = item.get("quote")
    if not isinstance(q,dict):
        return None
    bid,ask,stamp = (number(q.get(k)) for k in ("bidPrice","askPrice","quoteTime"))
    if not bid or not ask or bid>ask or not stamp or stamp>received*1000:
        return None
    at = stamp/1000
    realtime = item.get("realtime") is True
    valid = realtime and received-at<=30 and slot<=at<=received<slot+PERIOD
    trade = number(q.get("tradeTime"))
    row = dict(bid=bid,ask=ask,at=at,realtime=realtime,fresh=valid,
               volume=number(q.get("totalVolume")),bid_size=number(q.get("bidSize")),
               ask_size=number(q.get("askSize")))
    if trade and trade<=received*1000:
        row.update(last=number(q.get("lastPrice")),trade_at=trade/1000)
    return row


def step(root,now,lookup=fetch,clock=time.time):
    key = window(now,(root/"extended-hours").is_file())
    if not key:
        return 20
    day,phase,slot = key
    # Allow the first quotes of the new interval to arrive.
    if now.timestamp()<slot+20:
        return slot+20-now.timestamp()
    with closing(ledger(root)) as db:
        for idx,names in enumerate(BATCHES):
            if not slot<=clock()<slot+PERIOD-10:
                break
            with db:
                claimed = db.execute("""INSERT OR IGNORE INTO quotes
                    VALUES(?,?,?,?,'started',NULL,0,0,'{}')""",(*key,idx)).rowcount
            if not claimed:
                continue
            rows = {}
            state = "received"
            try:
                data = lookup(names)
                received = clock()
                if not isinstance(data,dict):
                    raise ValueError("Invalid quote payload")
                rows = {s:r for s in names if (r:=clean(data.get(s),s,received,slot))}
            except Exception as exc:
                received = clock()
                state = type(exc).__name__
            fresh = sum(row["fresh"] for row in rows.values())
            with db:
                db.execute("""UPDATE quotes SET state=?,received=?,fresh=?,stale=?,body=?
                    WHERE slot=? AND batch=?""",(state,received,fresh,len(rows)-fresh,
                                               encode(rows),slot,idx))
    return max(1,min(60,slot+PERIOD+20-clock()))


def read(root):
    return closing(sqlite3.connect((root/FILE).resolve().as_uri()+"?mode=ro",uri=True,timeout=2))


def report(root):
    if not (root/FILE).exists():
        return None
    with read(root) as db:
        day = db.execute("SELECT max(day) FROM quotes").fetchone()[0]
        rows = db.execute("""SELECT phase,count(distinct slot),sum(fresh),sum(stale),
            count(distinct slot)*?-sum(fresh+stale),max(received),
            sum(state!='received') FROM quotes WHERE day=? GROUP BY phase ORDER BY min(slot)""",
            (len(BASKET),day)).fetchall()
        from app.services import extended_sessions
        return dict(day=day,rows=rows,size=len(BASKET),extended=(root/"extended-hours").is_file(),
                    futures=extended_sessions.report(root))


def signals(root,start,end):
    """Fixed 25-minute comparisons in each session. Never forward-fill a missing pair."""
    if not (root/FILE).exists():
        return {}
    marks = {}
    with read(root) as db:
        for day,phase,slot,body in db.execute("""SELECT day,phase,slot,body FROM quotes
            WHERE day BETWEEN ? AND ? AND state='received'
            AND slot%3600 IN (0,1500,1800,3300)""",(start,end)):
            local = datetime.fromtimestamp(slot,EXCHANGE_TIMEZONE).strftime("%H:%M")
            if local not in ("09:00","09:25","09:30","09:55","19:30","19:55"):
                continue
            marks.setdefault((day,local),{}).update({
                s:(r["bid"]+r["ask"])/2 for s,r in json.loads(body).items() if r["fresh"]})
    result = {}
    for day,at in marks:
        if at not in ("09:25","09:55","19:55"):
            continue
        first = marks.get((day,{"09:25":"09:00","09:55":"09:30","19:55":"19:30"}[at]),{})
        last = marks[day,at]
        names = [s for s in (*SYMBOLS,*ETFS) if s in first and s in last]
        if "QQQ" in names and len(names)>=.8*(len(ETFS)+len(SYMBOLS)):
            result[day,at] = sum(last[s]>first[s] for s in names)/len(names)
    return result
