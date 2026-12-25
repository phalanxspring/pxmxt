"""Five-minute futures research calendar and coverage, separate from equity hours."""
from contextlib import closing
from datetime import timedelta
from functools import lru_cache
import os
import sqlite3

import pandas_market_calendars as mcal

from app.market_time import EXCHANGE_TIMEZONE

FILE = "futures-coverage-v1.sqlite"


@lru_cache(maxsize=12)
def intervals(day):
    frame = mcal.get_calendar("CME_Equity").schedule(day,day+timedelta(days=1),tz="UTC")
    return tuple((str(d.date()),r.market_open,r.break_start,r.break_end,r.market_close)
                 for d,r in frame.iterrows())


def window(now):
    if now.utcoffset() is None:
        raise ValueError("Aware time required")
    local = now.astimezone(EXCHANGE_TIMEZONE)
    for day,start,pause,resume,end in intervals(local.date()):
        if start<=now<end and not pause<=now<resume:
            minute = local.hour*60+local.minute
            phase = ("Overnight" if minute<240 or minute>=1200 else
                     "Premarket" if minute<570 else "Regular" if minute<960 else "After hours")
            return day,phase,int(now.timestamp())//300
    return None


def scheduled(root,now,collect):
    key = window(now)
    if not key:
        return
    path = root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    with closing(sqlite3.connect(path,timeout=2)) as db:
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS coverage(
                day TEXT, phase TEXT, slot INTEGER PRIMARY KEY, nq TEXT, es TEXT)""")
            if not db.execute("INSERT OR IGNORE INTO coverage VALUES(?,?,?,'pending','pending')",key).rowcount:
                return
        data = collect()
        states = []
        for name in ("/NQ","/ES"):
            item = data[name]
            state = item["status"]
            if state=="fresh" and int(item["at"])//300!=key[2]:
                state = "outside slot"
            states.append(state)
        with db:
            db.execute("UPDATE coverage SET nq=?,es=? WHERE slot=?",(*states,key[2]))


def report(root):
    path = root/FILE
    if not path.exists():
        return []
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            return db.execute("""SELECT day,phase,count(*),sum(nq='fresh'),sum(es='fresh'),
                sum(nq='fresh' AND es='fresh'),max(slot)*300 FROM coverage
                WHERE day IN (SELECT DISTINCT day FROM coverage ORDER BY day DESC LIMIT 2)
                GROUP BY day,phase ORDER BY max(slot) DESC""").fetchall()
    except sqlite3.Error:
        return []
