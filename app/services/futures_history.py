"""Private after-hours shadow ledger. No connection to the order or scoring paths."""
from collections import defaultdict
from contextlib import closing
import csv
from datetime import date, datetime, timezone
from hashlib import sha256
from io import TextIOWrapper
import json
import math
import os
from pathlib import Path
import sqlite3
from zipfile import ZipFile

from app.analytics import futures_replay as study
from app.market_time import EXCHANGE_TIMEZONE, exchange_date
from app.services import qqq_history as history, history_options as options
from app.services.index_futures import symbols

FILE = "futures-history-v1.sqlite"
HASH = {"ES":"2f5b4e0d599efad4774c4e3eb01d66b1a5a4840b2d5af43b2328bcf78884308e",
        "NQ":"7767159d99b06d3770c7d6c5a6123518533cce50e8bddb1475b230061050eedb"}
encode = history.encode


def ledger(root):
    path = root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    db = sqlite3.connect(path,timeout=2)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS jobs(source TEXT,contract TEXT,start TEXT,stop TEXT,
            state TEXT,n INTEGER,PRIMARY KEY(source,contract,start,stop));
        CREATE TABLE IF NOT EXISTS bars(source TEXT,contract TEXT,t INTEGER,price REAL,volume INTEGER,
            PRIMARY KEY(source,contract,t));
        CREATE TABLE IF NOT EXISTS trials(slot INTEGER PRIMARY KEY,day TEXT,inputs TEXT,results TEXT,
            choice INTEGER,reason TEXT);
        CREATE TABLE IF NOT EXISTS sessions(day TEXT PRIMARY KEY,source TEXT,contract TEXT,
            moments TEXT,scans INTEGER,eligible INTEGER);
    """)
    return db


def free_rows(path,root,start,end):
    if path.stat().st_size>25000000 or sha256(path.read_bytes()).hexdigest()!=HASH[root]:
        raise ValueError("Unexpected sample")
    minutes = defaultdict(list)
    with ZipFile(path) as z, z.open(root+"_Z26_1min_sample.csv") as raw:
        for stamp,o,h,l,c,v in list_header(TextIOWrapper(raw,encoding="utf8")):
            if not str(start)<=stamp[:10]<=str(end):
                continue
            local = datetime.fromisoformat(stamp).replace(tzinfo=EXCHANGE_TIMEZONE)
            if not (9<=local.hour<16) or local.second or local.microsecond:
                continue
            t = int(local.timestamp())
            low,high,price,opening,volume = float(l),float(h),float(c),float(o),int(v)
            if (0<low<=min(price,opening)<=max(price,opening)<=high<1e7 and 0<volume<1e9):
                minutes[t//300*300+300].append((t,price,volume))
    for t,values in minutes.items():
        if [x[0] for x in values]==list(range(t-300,t,60)):
            yield t,values[-1][1],sum(x[2] for x in values)


def list_header(stream):
    rows = csv.reader(stream)
    if next(rows)!=["timestamp","open","high","low","close","volume"]:
        raise ValueError("Unknown sample format")
    return rows


def save(db,source,name,start,end,rows,state):
    with db:
        db.executemany("INSERT OR IGNORE INTO bars VALUES(?,?,?,?,?)",
                       ((source,name,t,c,v) for t,c,v in rows))
        db.execute("INSERT OR REPLACE INTO jobs VALUES(?,?,?,?,?,?)",
                   (source,name,str(start),str(end),state,len(rows)))


def samples(db,start,end,directory):
    for root in HASH:
        if db.execute("SELECT 1 FROM jobs WHERE source='FRD' AND contract=?",("/"+root+"Z26",)).fetchone():
            continue
        try:
            rows = list(free_rows(directory/(root+".zip"),root,start,end))
            state = "loaded" if rows else "no overlap"
        except (ValueError,OSError):
            rows,state = [],"sample unavailable"
        save(db,"FRD","/"+root+"Z26",start,end,rows,state)


def fetch(name,start,end):
    from app.data.providers.schwab import SchwabMarketDataProvider
    from app.data.providers.schwab_auth import get_schwab_client
    if name not in symbols(start)[2:] or not 0<=(end-start).days<28:
        raise ValueError("Invalid futures request")
    provider = SchwabMarketDataProvider(get_schwab_client())
    rows = provider._prices(name,start,end,intraday=True,extended=True)
    return [(int(x.timestamp.timestamp())+300,x.close,x.volume) for x in rows
            if x.timestamp.timestamp()%300==0 and x.volume>0 and math.isfinite(x.close)
            and 0<x.close<1e7]


def jobs(sessions):
    # Current quarter and next quarter in roll month. Never splice intraday.
    groups = defaultdict(list)
    for day in sorted(sessions,reverse=True):
        for name in symbols(day)[2:]:
            if day.month%3 and name[3:]!=symbols(day)[2][3:]:
                continue
            groups[name].append(day)
    batches = []
    for name,days in groups.items():
        while days:
            stop = days[0]
            batch = [d for d in days if (stop-d).days<28]
            batches.append((name,batch[-1],stop))
            days = days[len(batch):]
    yield from sorted(batches,key=lambda x:x[2],reverse=True)


def download(db,sessions,read=fetch):
    for name,start,end in jobs(sessions):
        if db.execute("SELECT 1 FROM jobs WHERE source='Schwab' AND contract=? AND start=? AND stop=?",
                      (name,str(start),str(end))).fetchone():
            continue
        # Two empty/error probes per product are enough to stop a failed import.
        state = db.execute("SELECT count(*),coalesce(sum(n),0) FROM jobs WHERE source='Schwab' AND substr(contract,1,3)=?",
                           (name[:3],)).fetchone()
        if state[0]>=2 and not state[1]:
            continue
        try:
            rows = read(name,start,end)
            status = "loaded" if rows else "empty"
        except Exception as error:
            code = getattr(getattr(getattr(error,"__cause__",None),"response",None),"status_code",None)
            rows,status = [],("HTTP "+str(code) if type(code) is int else "unavailable")
        save(db,"Schwab",name,start,end,rows,status)
        return True
    return False


def reader(path):
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=.5)


def pair_for(db,session,prior):
    lo,hi = int(session.market_open.timestamp()),int(session.market_close.timestamp())
    # Select a shared expiry by previous session volume only, never today's outcome.
    for source in ("Schwab","FRD"):
        available = []
        for nq in (s for s in symbols(session.session_date) if s.startswith("/NQ") and len(s)==6):
            names = (nq,"/ES"+nq[3:])
            if not prior:
                continue
            totals = [db.execute("SELECT sum(volume) FROM bars WHERE source=? AND contract=? AND t>? AND t<=?",
                       (source,name,prior.market_open.timestamp(),prior.market_close.timestamp())).fetchone()[0]
                      for name in names]
            if all(v and v>=10000 for v in totals):
                available.append((min(totals),names))
        if available:
            _,names = max(available)
            pair = [{t:(price,v) for t,price,v in db.execute(
                "SELECT t,price,volume FROM bars WHERE source=? AND contract=? AND t>? AND t<=?",
                (source,name,lo,hi))} for name in names]
            if all(pair):
                return source,names[0][3:],pair
    return None


def replay_day(db,root,session,prior,qqq,has_chain):
    day = str(session.session_date)
    match = pair_for(db,session,prior)
    source,expiry,pair = match or ("none","",({},{}))
    moments = study.lead_lag(qqq,pair)
    records = {}
    if match and has_chain:
        for x in options.samples(root,day):
            slot = int(x[0].timestamp())//300
            if slot in records or exchange_date(x[0])!=session.session_date:
                raise ValueError("Bad replay slot")
            records[slot] = x
    eligible = 0
    with db:
        for slot,x in sorted(records.items()):
            if slot%3 or slot+3 not in records:
                continue
            later = records[slot+3]
            if abs((later[0]-x[0]).total_seconds()-900)>30:
                continue
            features = study.evidence(pair,x[0])
            if not features:
                continue
            rows = study.candidates(x[2])
            if not rows:
                continue
            eligible+=len(rows)
            previous = records.get(slot-1)
            if previous and 270<=(x[0]-previous[0]).total_seconds()<=330:
                move = 100*(x[1].underlying_price/previous[1].underlying_price-1)
                features.update(qqq_move=round(move,5),nq_minus_qqq_pp=round(features["nq"]["move"]-move,5))
            inputs = dict(rows=rows,futures=features,expiry=expiry,source=source)
            db.execute("INSERT OR IGNORE INTO trials(slot,day,inputs,results) VALUES(?,?,?,?)",
                       (slot,day,encode(inputs),encode(study.outcomes(x,later,rows))))
        db.execute("INSERT OR REPLACE INTO sessions VALUES(?,?,?,?,?,?)",
                   (day,source,expiry,encode(moments),len(records),eligible))


def build(db,root,sessions):
    if not (root/history.FILE).exists():
        return False
    with closing(reader(root/history.FILE)) as archive:
        days = sorted(sessions)
        done = {d for d, in db.execute("SELECT day FROM sessions")}
        for i in reversed(range(1,len(days))):
            d = days[i]
            if str(d) in done:
                continue
            row = archive.execute("SELECT bars FROM sessions WHERE day=? AND symbol='QQQ'",(str(d),)).fetchone()
            qqq = {b[0]+300:(b[4],b[5]) for b in json.loads(row[0])} if row else {}
            replay_day(db,root,sessions[d],sessions[days[i-1]],qqq,(root/"samples.sqlite").exists())
            return True
    return False


def report(root):
    if not (root/FILE).is_file():
        return None
    try:
        with closing(reader(root/FILE)) as db:
            jobs_done = db.execute("SELECT source,contract,state,count(*),sum(n) FROM jobs GROUP BY 1,2,3 ORDER BY 1,2").fetchall()
            coverage = db.execute("SELECT source,contract,min(day),max(day),count(*),sum(scans),sum(eligible) FROM sessions WHERE source!='none' GROUP BY 1,2").fetchall()
            values = []
            for raw, in db.execute("SELECT moments FROM sessions ORDER BY day DESC LIMIT 195"):
                values.extend(json.loads(raw))
            groups = defaultdict(list)
            reasons = defaultdict(int)
            dates = set()
            pending = 0
            for day,raw,payoff,choice,reason in db.execute(
                    "SELECT day,inputs,results,choice,reason FROM trials ORDER BY slot"):
                data = json.loads(raw)
                dates.add(day)
                selections = study.select(data["rows"],data["futures"],choice)
                if choice is None:
                    pending+=1
                else:
                    reasons[reason]+=1
                for name,pick in selections.items():
                    groups[name].append((selections["baseline"],pick,json.loads(payoff)))
            return dict(jobs=jobs_done,coverage=coverage,points=len(values),lags=study.correlations(values),
                        dates=sorted(dates),pending=pending,reasons=dict(reasons),
                        arms={k:study.summary(groups[k]) for k in study.ARMS})
    except (sqlite3.Error,ValueError,KeyError,TypeError):
        return None


def step(root,now):
    end = history.target(now)
    if end is None:
        return 300
    with closing(ledger(root)) as db:
        # One bounded import, pinned to the first completed session.
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS window_end(id INTEGER PRIMARY KEY, day TEXT)")
            db.execute("INSERT OR IGNORE INTO window_end VALUES(1,?)",(str(end),))
        stop = date.fromisoformat(db.execute("SELECT day FROM window_end WHERE id=1").fetchone()[0])
        if db.execute("SELECT 1 FROM window_end WHERE id=2").fetchone():
            return 86400
        sessions = history.days(stop)
        samples(db,min(sessions),stop,Path.home()/"Downloads/L321-research")
        if download(db,sessions):
            return 15
        for _ in range(8):
            if not build(db,root,sessions):
                with db:
                    db.execute("INSERT OR IGNORE INTO window_end VALUES(2,?)",(str(stop),))
                return 86400
        return 2


async def review(root):
    from app.services import ai_research as ai
    from app.services.model_scheduler import scheduler
    if (not os.getenv("DASHBOARD_QWEN_HOST") or (root/"pause-ai").exists()
            or scheduler.pending or scheduler.active.total() or not (root/FILE).exists()
            or history.target(datetime.now(timezone.utc)) is None):
        return 120
    with closing(reader(root/FILE)) as db:
        trial = db.execute("SELECT slot,inputs FROM trials WHERE choice IS NULL ORDER BY slot LIMIT 1").fetchone()
    if not trial:
        return 180
    slot,raw = trial
    inputs = json.loads(raw)
    ids = [0]+[r["rank"] for r in inputs["rows"]]
    result = await ai.ask("history_review",
        "Blind QQQ 15 minute historical comparison. Low maintenance. Select original rank or 0 "
        "to abstain. Favor positive net expectancy, limited loss and direction confirmed by "
        "both futures. Move and trend are 5 and 15 minute percent changes, relative is NQ minus "
        "ES percentage points. Consider acceleration_pp (change in 5m return), NQ divergence from QQQ "
        "and pace (volume vs prior 5m). Unsigned volume "
        "does not establish buyer or seller pressure. Dated contract may be thin near rollover. "
        "Use no outside knowledge or hindsight.",inputs,
        dict(rank=ai.option(ids),reason=ai.option(["confirmation","conflict","volume","risk","uncertain"])))
    with closing(ledger(root)) as db,db:
        db.execute("UPDATE trials SET choice=?,reason=? WHERE slot=? AND inputs=? AND choice IS NULL",
                   (result["rank"],result["reason"],slot,raw))
    return 30
