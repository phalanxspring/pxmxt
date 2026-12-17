"""Isolated, after-hours cross-market shadow ledger."""
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
import json
import os
import sqlite3
import time

from app.analytics import economy as model
from app.market_time import exchange_date
from app.services import economic_sources as public
from app.services import qqq_history as h

FILE = "economic-shadow-v1.sqlite"


def ledger(root):
    db = h.ledger(root, FILE)
    db.executescript("""
        CREATE INDEX IF NOT EXISTS session_day ON sessions(day);
        CREATE TABLE IF NOT EXISTS vintages(name TEXT,day TEXT,received REAL,value REAL,
            PRIMARY KEY(name,day,received));
        CREATE TABLE IF NOT EXISTS daily(symbol TEXT,day TEXT,received REAL,price REAL,
            PRIMARY KEY(symbol,day));
        CREATE TABLE IF NOT EXISTS jobs(day TEXT,name TEXT,at REAL,state TEXT,n INTEGER,tries INTEGER,
            PRIMARY KEY(day,name));
    """)
    return db


def daily_lookup(symbol,start,end):
    from app.data.providers.schwab import SchwabMarketDataProvider
    from app.data.providers.schwab_auth import get_schwab_client
    if symbol not in h.SYMBOLS:
        raise ValueError("Unsupported daily series")
    return SchwabMarketDataProvider(get_schwab_client()).economic_history(
        symbol,start,end,intraday=False)


def intraday_lookup(symbol,start,end):
    from app.data.providers.schwab import SchwabMarketDataProvider
    from app.data.providers.schwab_auth import get_schwab_client
    return SchwabMarketDataProvider(get_schwab_client()).economic_history(
        symbol,start,end,intraday=True), []


def planned(end):
    return [*public.urls(end), *("Daily "+s for s in h.SYMBOLS), *model.UNIVERSE]


def next_job(db,end,now):
    jobs = {s:(at,state,n) for s,at,state,n in db.execute(
        "SELECT name,at,state,tries FROM jobs WHERE day=?",(str(end),))}
    for name,(at,state,n) in jobs.items():
        if n<2 and (state=="ValidationError" or (
                state=="ValueError" and name.startswith("Treasury ") and
                int(name.split()[1])<(min(h.days(end))-timedelta(days=31)).year)):
            if name in planned(end):
                return name
    for name in planned(end):
        if name not in jobs:
            return name
    for name,(at,state,n) in jobs.items():
        if state not in ("complete","excluded gaps","outside window") and now-at>=3600 and n<2 and name in planned(end):
            return name
    return None


def ingest(db,name,end,t,fetch,price,macro):
    sessions = h.days(end)
    start = min(sessions)
    state = "complete"
    if name in public.urls(end):
        begin = start-timedelta(days=31)
        if name.startswith("Treasury ") and int(name.split()[1]) < begin.year:
            return "outside window",0
        records = macro(name,begin,end)
        with db:
            db.executemany("INSERT INTO vintages SELECT ?,?,?,? WHERE ? IS NOT "
                           "(SELECT value FROM vintages WHERE name=? AND day=? ORDER BY received DESC LIMIT 1)",
                           [(s,d,t,v,v,s,d) for (s,d),v in records.items()])
        if name in public.CBOE and max(d for _,d in records)<str(end):
            state = "awaiting close"
        return state,len(records)
    if name.startswith("Daily "):
        s = name.split()[1]
        last = db.execute("SELECT max(day) FROM daily WHERE symbol=?",(s,)).fetchone()[0]
        begin = date.fromisoformat(last) if last else end-timedelta(days=1826)
        bars = price(s,begin,end)
        prices = {}
        for b in bars:
            day = exchange_date(b.timestamp)
            if begin<=day<=end and b.volume>0 and 0<b.close<1e7:
                if day in prices:
                    raise ValueError("Duplicate daily observation")
                prices[day] = b.close
        with db:
            db.executemany("INSERT OR IGNORE INTO daily VALUES(?,?,?,?)",
                           [(s,str(d),t,v) for d,v in prices.items()])
        return ("complete" if end in prices else "missing close"),len(prices)
    if name not in model.UNIVERSE:
        raise ValueError("Unknown series")
    history = {d:(state,n) for d,state,n in db.execute(
        "SELECT day,state,tries FROM imports WHERE symbol=? AND day>=?",(name,str(start)))}
    wanted = {}
    for d,session in sessions.items():
        if name in model.STOCKS and name not in model.members(str(d)):
            continue
        status,n = history.get(str(d),("",0))
        if status!="complete" and n<2:
            wanted[d] = session
    if not wanted:
        return ("excluded gaps" if any(s!="complete" for s,_ in history.values()) else state),0
    # Transport failures use the per-session job retry budget, not the
    # per-date grid retry budget. An outage must not permanently lose history.
    fetched = fetch(name,min(wanted),max(wanted))
    error = h.download(db,name,wanted,t,lambda *_: fetched)
    n = db.execute("SELECT count(*) FROM imports WHERE symbol=? AND attempted=? AND state='complete'",
                   (name,t)).fetchone()[0]
    return error or ("complete" if n==len(wanted) else "partial"),n


def sessions(db,base,end,root):
    from app.services import market_snapshots
    calendar = h.days(end)
    start = str(min(calendar))
    snapshots = market_snapshots.signals(root,start,str(end))
    obs = defaultdict(dict)
    for s,d,v in db.execute("SELECT name,day,value FROM vintages WHERE day>=? ORDER BY received",(start,)):
        if s not in public.BLS:
            obs[d].setdefault(s,v)
    # Never substitute an older close across a gap in a required prior session.
    dates = sorted(map(str,calendar))
    prev = dict(zip(dates[1:],dates))
    for day,raw,close in base.execute(
            "SELECT day,bars,close FROM sessions WHERE symbol='QQQ' AND day BETWEEN ? AND ? ORDER BY day",
            (start,str(end))):
        q = json.loads(raw)
        grid = [bar[0] for bar in q]
        series = {"QQQ":q}
        for name,data in db.execute("SELECT symbol,bars FROM sessions WHERE day=?",(day,)):
            rows = json.loads(data)
            if [bar[0] for bar in rows]==grid:
                series[name] = rows
        bars = [dict(timestamp=datetime.fromtimestamp(t,timezone.utc),open=o,high=hi,low=lo,close=c,volume=v)
                for t,o,hi,lo,c,v in q]
        features = dict(obs.get(prev.get(day),{}))
        for label,source in (("Premarket breadth",(day,"09:25")),
                             ("Opening breadth",(day,"09:55")),
                             ("Prior extended breadth",(prev.get(day),"19:55"))):
            if source in snapshots:
                features[label] = snapshots[source]
        yield day,bars,close,series,features


def read_only(path):
    return closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=2))


def step(root,now,fetch=intraday_lookup,price=daily_lookup,macro=public.fetch):
    end = h.target(now)
    if not end or not (root/h.FILE).exists():
        return 300
    t = now.timestamp()
    with closing(ledger(root)) as db:
        name = next_job(db,end,t)
        if name:
            try:
                state,n = ingest(db,name,end,t,fetch,price,macro)
            except Exception as exc:
                state,n = type(exc).__name__,0
            with db:
                db.execute("""INSERT INTO jobs VALUES(?,?,?,?,?,1) ON CONFLICT(day,name)
                     DO UPDATE SET at=excluded.at,state=excluded.state,n=excluded.n,tries=tries+1""",
                     (str(end),name,t,state,n))
            return 5 if state in ("complete","partial","excluded gaps","awaiting close","outside window") else 90
        last = db.execute("SELECT created FROM runs WHERE day=?",(str(end),)).fetchone()
        newest = db.execute("SELECT max(at) FROM jobs").fetchone()[0]
        with read_only(root/h.FILE) as base:
            source = base.execute("SELECT max(received) FROM sessions WHERE symbol='QQQ'").fetchone()[0]
            if source and (not last or last[0]<max(newest,source)):
                body = model.compare(sessions(db,base,end,root))
                body["daily"] = model.daily_study(db.execute(
                    "SELECT symbol,day,price FROM daily WHERE day BETWEEN ? AND ? ORDER BY day",
                    (str(end-timedelta(days=1826)),str(end))))
                if body["latest"]:
                    with db:
                        db.execute("INSERT OR REPLACE INTO runs(day,created,body) VALUES(?,?,?)",
                                   (str(end),t,h.encode(body)))
    return 600


async def review(root):
    from app.services import ai_research as ai
    from app.services.model_scheduler import scheduler
    if (not h.target(datetime.now(timezone.utc)) or not os.getenv("DASHBOARD_QWEN_HOST")
            or (root/"pause-ai").exists() or scheduler.pending or scheduler.active.total()
            or not (root/FILE).exists()):
        return 120
    with closing(ledger(root)) as db:
        row = db.execute("SELECT day,created,body FROM runs WHERE review IS NULL ORDER BY day DESC LIMIT 1").fetchone()
        if not row:
            return 300
        body = json.loads(row[2])
        tests = body["tests"]
        if not tests:
            return 900
        choices = ["uncertain"]+[x["name"] for x in tests]
        response = await ai.ask("history_review",
            "Review retrospective QQQ evidence for low-maintenance research only. Choose one signal "
            "for follow-up and one caveat. Lower matched Brier is better. Do not infer option profit "
            "or causation. Choose uncertain if unsupported.",
            dict(tests=tests,session=body["latest"]),
            dict(study=ai.option(choices),caution=ai.option(["sparse matches","touch risk",
                 "conflicting signals","selection bias","uncertain"])))
        with db:
            db.execute("UPDATE runs SET review=?,reviewed=? WHERE day=? AND created=? AND review IS NULL",
                       (h.encode(response),time.time(),row[0],row[1]))
    return 300


def report(root):
    path = root/FILE
    if not path.exists():
        return None
    with read_only(path) as db:
        day = db.execute("SELECT max(day) FROM jobs").fetchone()[0]
        if not day:
            return None
        jobs = db.execute("SELECT name,state,n FROM jobs WHERE day=? ORDER BY name",(day,)).fetchall()
        run = db.execute("SELECT day,body,review FROM runs ORDER BY day DESC LIMIT 1").fetchone()
        macro = db.execute("""SELECT name,day,value FROM (
            SELECT *,row_number() OVER(PARTITION BY name ORDER BY day DESC,received DESC) AS rn
            FROM vintages) WHERE rn=1 ORDER BY name""").fetchall()
        coverage = db.execute("""SELECT symbol,count(*),min(day),max(day) FROM sessions
            WHERE day>=? GROUP BY symbol""",(str(min(h.days(date.fromisoformat(day)))),)).fetchall()
        return dict(day=day,mb=round(path.stat().st_size/1048576,2),jobs=jobs,
                    expected=len(planned(date.fromisoformat(day))),coverage=coverage,macro=macro,
                    asof=run and run[0],results=json.loads(run[1]) if run else None,
                    review=json.loads(run[2]) if run and run[2] else None)
