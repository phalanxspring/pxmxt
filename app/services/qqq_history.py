"""Bounded after-hours historical research. No writes to prospective ledgers."""
import asyncio
from calendar import monthrange
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import json
import logging
from math import isfinite
import os
import shutil
import sqlite3
import time

from app.analytics.qqq_history import walk_forward
from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import exchange_date
from app.services import history_options as options
from app.services.qqq_research import ROOT, RESERVE
from app.services.session_preview import session_window
from functools import lru_cache

FILE = "historical-qqq-v1.sqlite"
SYMBOLS = ("QQQ","SPY","IWM","TLT","SMH")
LOG = logging.getLogger(__name__)
ONE = timedelta(days=1)


def encode(x):
    return json.dumps(x,allow_nan=False,separators=(",",":"))


def ledger(root, filename=FILE):
    path = root/filename
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    db = sqlite3.connect(path,timeout=2)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS sessions(symbol TEXT,day TEXT,bars TEXT,close REAL,
            received REAL, PRIMARY KEY(symbol,day));
        CREATE TABLE IF NOT EXISTS imports(symbol TEXT,day TEXT,state TEXT,attempted REAL,
            tries INTEGER,PRIMARY KEY(symbol,day));
        CREATE TABLE IF NOT EXISTS runs(day TEXT PRIMARY KEY,created REAL,body TEXT,review TEXT,reviewed REAL);
        CREATE TABLE IF NOT EXISTS spreads(day TEXT PRIMARY KEY,body TEXT,created REAL);
    """)
    return db


@lru_cache(maxsize=4)
def days(end):
    month = end.month-9
    year = end.year
    if month<=0:
        month+=12
        year-=1
    start = date(year,month,min(end.day,monthrange(year,month)[1]))+ONE
    return {s.session_date:s for i in range((end-start).days+1)
            if (s:=get_market_session(MarketCalendar.NYSE,start+timedelta(days=i)))}


def target(now):
    previous,upcoming = session_window(now)
    if not upcoming or upcoming-now<timedelta(minutes=15):
        return None
    session = get_market_session(MarketCalendar.NYSE,exchange_date(previous))
    if now>=session.market_close+timedelta(minutes=30):
        return session.session_date
    return None


def lookup(symbol,start,end):
    from app.data.providers.schwab import SchwabMarketDataProvider
    from app.data.providers.schwab_auth import get_schwab_client
    provider = SchwabMarketDataProvider(get_schwab_client())
    bars = provider.research_five_minutes(symbol,start,end)
    daily = provider.get_historical_prices(symbol,start_date=start,end_date=end) if symbol=="QQQ" and bars else []
    return bars,daily


def normalize(session,bars,daily,require_close):
    if not bars:
        return "missing",None
    count = int((session.market_close-session.market_open).total_seconds()/300)
    ordered = sorted(bars,key=lambda r:r.timestamp)
    if len(ordered)!=count or any(b.timestamp!=session.market_open+timedelta(minutes=5*i)
                                  for i,b in enumerate(ordered)):
        return "incomplete grid",None
    if any(not all(isfinite(x) and x>0 for x in (b.open,b.high,b.low,b.close,b.volume))
           for b in ordered):
        return "invalid bar",None
    if require_close:
        if daily is None or not isfinite(daily.close) or daily.volume<=0:
            return "missing daily close",None
        if abs(daily.close/ordered[-1].close-1)>.01:
            return "inconsistent close",None
    return "complete",encode([[int(b.timestamp.timestamp()),b.open,b.high,b.low,b.close,b.volume] for b in ordered])


def download(db,symbol,sessions,now,fetch=lookup):
    start,end = min(sessions),max(sessions)
    grouped,closes = defaultdict(list),{}
    error = None
    try:
        bars,daily = fetch(symbol,start,end)
        for b in bars:
            day = exchange_date(b.timestamp)
            if day in sessions:
                grouped[day].append(b)
        for b in daily:
            day = exchange_date(b.timestamp)
            if day in closes:
                raise ValueError("Duplicate daily close")
            closes[day] = b
    except Exception as exc:
        error = type(exc).__name__
    with db:
        for day,session in sessions.items():
            daily = closes.get(day)
            state,body = (error,None) if error else normalize(session,grouped[day],daily,symbol=="QQQ")
            if body:
                db.execute("INSERT OR IGNORE INTO sessions VALUES(?,?,?,?,?)",
                           (symbol,str(day),body,daily.close if daily else None,now))
            db.execute("""INSERT INTO imports VALUES(?,?,?,?,1) ON CONFLICT(symbol,day)
                DO UPDATE SET state=excluded.state,attempted=excluded.attempted,tries=tries+1""",
                (symbol,str(day),state,now))
    return error


def next_window(db,sessions,now):
    states = {(s,date.fromisoformat(d)):(status,t,n) for s,d,status,t,n in db.execute(
        "SELECT symbol,day,state,attempted,tries FROM imports")}
    # Newest first. One month per symbol before moving to earlier dates.
    for day in reversed(sorted(sessions)):
        for symbol in SYMBOLS:
            if (symbol,day) not in states:
                return symbol,{d:v for d,v in sessions.items() if 0<=(day-d).days<30
                               and (symbol,d) not in states}
    for (symbol,day),(state,at,n) in states.items():
        if day in sessions and state!="complete" and n<2 and now-at>=3600:
            return symbol,{d:sessions[d] for d in sessions if (symbol,d) in states
                           and states[symbol,d][0]!="complete" and states[symbol,d][2]<2
                           and now-states[symbol,d][1]>=3600 and 0<=(d-day).days<10}
    return None


def build(db,end,now):
    sessions = days(end)
    qqq = []
    peers = defaultdict(dict)
    for symbol,day,raw,price in db.execute(
            "SELECT symbol,day,bars,close FROM sessions WHERE day BETWEEN ? AND ? ORDER BY day",
            (str(min(sessions)),str(end))):
        bars = [dict(timestamp=datetime.fromtimestamp(t,timezone.utc),open=o,high=h,low=l,close=c,volume=v)
                for t,o,h,l,c,v in json.loads(raw)]
        if symbol=="QQQ":
            qqq.append((day,bars,price))
        else:
            peers[day][symbol] = bars
    body = walk_forward(qqq,peers)
    eligible = bool(body["evaluated"] and body["evaluated"]["days"]>=60
                    and len(qqq)>=.95*len(sessions)
                    and body["evaluated"]["brier"]<body["evaluated"]["baseline"])
    body.update(historical_review=eligible,start=str(min(sessions)),end=str(end),expected=len(sessions),usable=len(qqq))
    with db:
        db.execute("INSERT OR REPLACE INTO runs(day,created,body) VALUES(?,?,?)",
                   (str(end),now,encode(body)))


def step(root,now,fetch=lookup):
    end = target(now)
    if not end:
        return 300
    t = now.timestamp()
    with closing(ledger(root)) as db:
        sessions = days(end)
        window = next_window(db,sessions,t)
        if window:
            error = download(db,*window,t,fetch)
            return 120 if error else 2
        last = db.execute("SELECT created FROM runs WHERE day=?",(str(end),)).fetchone()
        newest = db.execute("SELECT max(attempted) FROM imports").fetchone()[0]
        if not last or last[0]<newest:
            build(db,end,t)
            return 5
    return 900


def options_step(root,now):
    end = target(now)
    path = root/"samples.sqlite"
    if not end or not path.exists():
        return 300
    with closing(ledger(root)) as db:
        done = {r[0] for r in db.execute("SELECT day FROM spreads")}
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as src:
            days_available = [r[0] for r in src.execute("""SELECT DISTINCT substr(attempted,1,10)
                FROM samples WHERE payload IS NOT NULL AND substr(attempted,1,10)<=?
                ORDER BY 1 DESC LIMIT 190""",(str(end),))]
        for day in days_available:
            if day not in done:
                result = options.replay_day(options.samples(root,day))
                with db:
                    db.execute("INSERT OR IGNORE INTO spreads VALUES(?,?,?)",(day,encode(result),time.time()))
                return 5
    return 900


def average_options(db):
    total = defaultdict(Counter)
    skipped = Counter()
    days_used = 0
    for raw, in db.execute("SELECT body FROM spreads ORDER BY day DESC LIMIT 190"):
        body = json.loads(raw)
        days_used+=1
        skipped.update(body["skipped"])
        for row in body["groups"]:
            key = row.pop("strategy"),row.pop("minutes")
            total[key].update(row)
    groups = []
    for (strategy,horizon),c in sorted(total.items()):
        n = c["matched"]
        groups.append(dict(strategy=strategy,minutes=horizon,n=n,tested=c["tested"],
            wins=c["wins"],average=c["gross_after_costs"]/n if n else None))
    return dict(days=days_used,groups=groups,skipped=dict(skipped))


def report(root=ROOT):
    from app.services import economy, market_snapshots, futures_history, exit_study, entry_study, qqq_lab, flow_history, execution_evidence
    try:
        snapshots = market_snapshots.report(root)
    except sqlite3.Error:
        snapshots = None
    try:
        context = economy.report(root)
    except sqlite3.Error:
        context = None
    path = root/FILE
    if not path.exists():
        return None
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        row = db.execute("SELECT created,body,review,reviewed FROM runs ORDER BY day DESC LIMIT 1").fetchone()
        end = db.execute("SELECT max(day) FROM imports").fetchone()[0]
        start = str(min(days(date.fromisoformat(end)))) if end else ""
        coverage = db.execute("""SELECT symbol,count(*),sum(json_array_length(bars)),min(day),max(day)
            FROM sessions WHERE day>=? GROUP BY symbol""",(start,)).fetchall()
        gaps = db.execute("""SELECT symbol,state,count(*) FROM imports WHERE day>=? AND state!='complete'
            GROUP BY symbol,state""",(start,)).fetchall()
        return dict(mb=round(path.stat().st_size/1048576,2),coverage=coverage,gaps=gaps,
            results=json.loads(row[1]) if row else None,created=row and row[0],
            review=json.loads(row[2]) if row and row[2] else None,reviewed=row and row[3],
            options=average_options(db),economy=context,snapshots=snapshots,
            futures=futures_history.report(root),retention=exit_study.report(root),
            execution=execution_evidence.report(root),flow=flow_history.report(root),lab=qqq_lab.report(root),entry=entry_study.load(root))


async def review(root):
    from app.services import ai_research as ai
    from app.services.model_scheduler import scheduler
    if target(datetime.now(timezone.utc)) is None or not os.getenv("DASHBOARD_QWEN_HOST") or (root/"pause-ai").exists() or scheduler.pending or scheduler.active.total():
        return 60
    with closing(ledger(root)) as db:
        row = db.execute("SELECT day,created,body FROM runs WHERE review IS NULL ORDER BY day DESC LIMIT 1").fetchone()
        if not row:
            return 300
        data = json.loads(row[2])
        if not data["cases"]:
            return 600
        cases = data["cases"]
        response = await ai.ask("history_review",
            "Retrospective QQQ synthetic strikes only. Classify each case in order. "
            "touched means path crossed the threshold, safe means finished on favorable side. "
            "Use failed_close if unsafe, recovery for touched and safe, reversal for other reversals. "
            "Identify which similarity dimension merits prospective research, never infer causality.",
            dict(cases=cases,volatility=data["reversals"],benchmarks=data["peers"]),
            dict(labels=ai.schema_list(["failed_close","recovery","reversal","unknown"],len(cases)),
                 study=ai.option(["time","volatility","trend","benchmark","uncertain"])))
        with db:
            db.execute("UPDATE runs SET review=?,reviewed=? WHERE day=? AND created=? AND review IS NULL",
                       (encode(response),time.time(),row[0],row[1]))
    return 300


async def loop(root,operation):
    while True:
        delay = 180
        try:
            if (root/"enabled").is_file() and shutil.disk_usage(root).free>RESERVE:
                if asyncio.iscoroutinefunction(operation):
                    delay = await operation(root)
                else:
                    delay = await asyncio.to_thread(operation,root,datetime.now(timezone.utc))
        except Exception as exc:
            LOG.warning("Historical %s unavailable (%s)",operation.__name__,type(exc).__name__)
        await asyncio.sleep(delay)


async def run(root=ROOT):
    from app.services import outage_recovery, flow_pairs, managed_study, closing_reports
    from app.services import economy, market_snapshots, futures_history, exit_study, entry_study, qqq_lab, flow_history, execution_evidence
    async with asyncio.TaskGroup() as group:
        for work in (step,options_step,review,economy.step,economy.review,market_snapshots.step,outage_recovery.step,
                     futures_history.step,futures_history.review,exit_study.step,entry_study.step,
                     execution_evidence.step,execution_evidence.review,
                     closing_reports.step,managed_study.step,flow_pairs.step,qqq_lab.step,qqq_lab.review,flow_history.step,flow_history.review):
            group.create_task(loop(root,work))
