"""Owner-only QQQ memory readiness and bounded evidence of successful inference."""
from collections import defaultdict
from contextlib import closing
from datetime import datetime,timedelta,timezone
import json
import logging
import math
import sqlite3
import time

from app.market_calendar import MarketCalendar,get_market_session
from app.market_time import exchange_date
from app.services import managed_study as study
from app.services.exit_study import read

LOG=logging.getLogger(__name__)


def record(root,path,profiles,at=None):
    """A response receipt does not establish causal influence on a decision."""
    file=root/study.paper.STUDY
    if not file.is_file() or path not in ("discovery","paper"):
        return
    try:
        arms={name for profile in profiles for name in profile["portfolios"] if name in study.ARMS}
        if not arms:
            return
        stamp=time.time() if at is None else at
        with closing(sqlite3.connect(file.resolve().as_uri()+"?mode=rw",uri=True,timeout=.1)) as db,db:
            db.execute("""CREATE TABLE IF NOT EXISTS memory_receipts(
                arm TEXT,path TEXT,at REAL,PRIMARY KEY(arm,path))""")
            db.executemany("""INSERT INTO memory_receipts VALUES(?,?,?) ON CONFLICT(arm,path)
                DO UPDATE SET at=excluded.at WHERE excluded.at>memory_receipts.at""",
                [(arm,path,stamp) for arm in arms])
    except (OSError,sqlite3.Error,KeyError,TypeError):
        LOG.warning("Managed memory receipt unavailable")


def progress(days):
    # Each new session needs at least one close. Account for older days rolling out.
    trades=len(days)
    sessions=len(set(days))
    for extra in range(study.MIN_TRADES+1):
        remaining=days[:study.WINDOW-extra]
        if len(remaining)+extra>=study.MIN_TRADES and len(set(remaining))+extra>=study.MIN_DAYS:
            return dict(trades=trades,sessions=sessions,need=extra,
                        days_needed=max(0,study.MIN_DAYS-len(set(remaining))))
    raise ValueError("Invalid criteria")


def status(root,now=None):
    now=now or datetime.now(timezone.utc)
    day=exchange_date(now)
    session=get_market_session(MarketCalendar.NYSE,day)
    if not session or now>=session.market_close:
        for _ in range(14):
            day+=timedelta(days=1)
            if get_market_session(MarketCalendar.NYSE,day):
                break
        else:
            raise ValueError("Next session unavailable")
    groups=defaultdict(list)
    receipts=defaultdict(dict)
    file=root/study.paper.STUDY
    if file.is_file():
        with closing(read(file)) as db:
            db.execute("BEGIN")
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='memory_receipts'").fetchone():
                for arm,path,stamp in db.execute("SELECT arm,path,at FROM memory_receipts"):
                    receipts[arm][path]=stamp
            for arm,d,slot,net,style,regime,key in study.outcomes(db,day):
                if regime!="unknown" and math.isfinite(net):
                    groups[arm,style,regime,key].append(d)
    result=[]
    for arm in study.ARMS:
        items=[dict(strategy=s,regime=r,signature=json.loads(k),**progress(days))
               for (a,s,r,k),days in groups.items() if a==arm]
        items.sort(key=lambda x:(x["need"],x["days_needed"],-x["trades"],-x["sessions"],x["strategy"]))
        result.append(dict(arm=arm,closest=items[0] if items else progress([]),groups=items,
                           receipts=receipts[arm]))
    return dict(session=str(day),trades=study.MIN_TRADES,days=study.MIN_DAYS,
                window=study.WINDOW,portfolios=result)
