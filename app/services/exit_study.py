"""After-hours, owner-only study from local QQQ research. No broker or order access."""
from contextlib import closing
from datetime import date, datetime, timezone
import json
import os
import sqlite3

from app.analytics import exit_retention as study
from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import exchange_date
from app.services import history_options, qqq_history, paper_returns

FILE = "exit-retention-v1.sqlite"


def read(path):
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=.5)


def step(root,now):
    end = qqq_history.target(now)
    if not end or not (root/"samples.sqlite").exists():
        return 300
    with closing(read(root/"samples.sqlite")) as src:
        days = src.execute("""SELECT substr(attempted,1,10),count(*),max(slot)
            FROM samples WHERE payload IS NOT NULL AND substr(attempted,1,10)<=?
            GROUP BY 1 ORDER BY 1 DESC LIMIT 190""",(str(end),)).fetchall()
    path = root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    with closing(sqlite3.connect(path,timeout=2)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS paths(day TEXT PRIMARY KEY,n INTEGER,
                       last INTEGER,body TEXT,updated REAL)""")
        for day,n,last in days:
            if db.execute("SELECT 1 FROM paths WHERE day=? AND n=? AND last=?",(day,n,last)).fetchone():
                continue
            try:
                result = study.paths(day,history_options.samples(root,day))
            except (ValueError,KeyError,TypeError,ArithmeticError,OSError,EOFError):
                result = None
            with db:
                db.execute("INSERT OR REPLACE INTO paths VALUES(?,?,?,?,?)",
                           (day,n,last,qqq_history.encode(result),now.timestamp()))
            return 3
    return 900


def report(root,now=None):
    now = now or datetime.now(timezone.utc)
    if not (root/FILE).exists():
        return None
    try:
        with closing(read(root/FILE)) as db:
            days = db.execute("SELECT day,body FROM paths WHERE day<=? ORDER BY day DESC LIMIT 190",
                              (str(exchange_date(now)),)).fetchall()
        if not days:
            return None
        entries = []
        attempts = invalid = 0
        for day,raw in days:
            body = json.loads(raw)
            if body is None:
                invalid+=1
                continue
            attempts+=body["attempts"]
            entries.extend(body["cases"])
        prices = paper_returns.closes(root,date.fromisoformat(days[-1][0]),exchange_date(now),now)
        settled = {}
        for day,price in prices.items():
            session = get_market_session(MarketCalendar.NYSE,date.fromisoformat(day))
            if session and session.market_close<=now and price:
                settled[day] = price
        groups = {"All verticals":entries,
                  "0 DTE":[c for c in entries if c["expiry"]==c["day"]],
                  "Later expiry":[c for c in entries if c["expiry"]>c["day"]]}
        for strategy in sorted({c["strategy"] for c in entries}):
            groups[strategy.replace("_"," ").title()] = [c for c in entries if c["strategy"]==strategy]
        return dict(start=days[-1][0],end=days[0][0],attempts=attempts,invalid=invalid,
                    groups={k:study.summarize(v,settled) for k,v in groups.items() if v})
    except (sqlite3.Error,ValueError,KeyError,TypeError,ArithmeticError):
        return None
