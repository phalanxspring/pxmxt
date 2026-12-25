"""QQQ same-clock descriptive risk from completed sessions only."""
from contextlib import closing
from datetime import date, timedelta
from functools import lru_cache
import json
import math
import sqlite3

from app.market_calendar import get_market_session, MarketCalendar
from app.market_time import exchange_date
from app.services.qqq_research import ROOT


def previous(day):
    for i in range(1,11):
        d = day - timedelta(days=i)
        if get_market_session(MarketCalendar.NYSE,d):
            return d


@lru_cache(maxsize=3)
def history(path,day,modified):
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=.2)) as db:
        rows = {date.fromisoformat(d):(json.loads(b),c) for d,b,c in db.execute(
            "SELECT day,bars,close FROM sessions WHERE symbol='QQQ' AND day<? ORDER BY day DESC LIMIT 252",
            (str(day),))}
    valid = []
    for d,(bars,close) in rows.items():
        session = get_market_session(MarketCalendar.NYSE,d)
        prior = rows.get(previous(d))
        if not session or not prior or len(bars)!=78:
            continue
        if not all(len(b)>=5 and b[0]==session.market_open.timestamp()+300*i and
                   all(math.isfinite(v) and v>0 for v in b[1:5]) and b[3]<=b[4]<=b[2]
                   for i,b in enumerate(bars)):
            continue
        if close>0 and prior[1]>0:
            valid.append((bars,close,prior[1]))
    return rows[previous(day)][1],valid


def bucket(move):
    return 2 if move>=1.5 else -2 if move<=-1.5 else 0 if abs(move)<=.5 else (1 if move>0 else -1)


def compare(spot,base,n,valid):
    move = 100*(spot-base)/base
    peers = []
    for bars,close,prior in valid:
        p = bars[n-1][4]
        if bucket(100*(p-prior)/prior)!=bucket(move):
            continue
        lows = min([close]+[b[3] for b in bars[n:]])
        highs = max([close]+[b[2] for b in bars[n:]])
        peers.append((lows<=p*.995,close<=p*.995,highs>=p*1.005,close>=p*1.005,
                      (close-prior)*(p-prior)<0))
    result = dict(day_pct=round(move,3), peers=len(peers), sparse=len(peers)<20,
                  minutes_after_open=n*5)
    if peers:
        result.update(zip(("down_touch","down_close","up_touch","up_close","flip"),map(sum,zip(*peers))))
    return result


def describe(at,spot,root=ROOT):
    try:
        day = exchange_date(at)
        session = get_market_session(MarketCalendar.NYSE,day)
        if not session or not session.market_open<=at<session.market_close or (
                session.market_close-session.market_open).total_seconds()!=23400:
            return None
        n = int((at-session.market_open).total_seconds()//300)
        if not 1<=n<78:
            return None
        path = root/"historical-qqq-v1.sqlite"
        base,valid = history(path,day,path.stat().st_mtime_ns)
        result = compare(spot,base,n,valid)
        path = root/"samples.sqlite"
        if path.exists():
            import gzip
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=.2)) as db:
                slot = int(at.timestamp())//300
                row = db.execute("SELECT payload FROM samples WHERE slot=? AND payload IS NOT NULL",(slot-6,)).fetchone()
                if row and n>=6:
                    prior = json.loads(gzip.decompress(row[0]))
                    from datetime import datetime
                    elapsed = (at-datetime.fromisoformat(prior["spot_time"])).total_seconds()
                    if 1500<=elapsed<=2100:
                        result["recent_pct"] = round(100*(spot/prior["chain"]["underlying_price"]-1),3)
                        result["recent_minutes"] = round(elapsed/60)
        return result
    except (OSError,sqlite3.Error,ArithmeticError,TypeError,KeyError,ValueError,IndexError,EOFError):
        return None
