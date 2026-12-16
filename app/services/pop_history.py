"""Local QQQ samples. No provider I/O. Keep browser and scheduled cadences separate."""
from collections import defaultdict
from contextlib import closing
from datetime import datetime,timezone
import hashlib
import json
import os
import shutil
import sqlite3

from app.analytics.stability import summarize,calibrate
from app.market_calendar import MarketCalendar,get_market_session
from app.market_time import exchange_date
from app.services.qqq_research import ROOT,RESERVE

FILE = "probability-v1.sqlite"


def ledger(root):
    path = root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    db = sqlite3.connect(path,timeout=.35)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS points(k TEXT,at REAL,p REAL,PRIMARY KEY(k,at));
        CREATE INDEX IF NOT EXISTS recent ON points(at);
        CREATE TABLE IF NOT EXISTS outcomes(day TEXT,slot INTEGER,rank INTEGER,
            bucket TEXT,p REAL,y INTEGER,identity TEXT,pnl REAL,stable REAL,pick INTEGER,
            PRIMARY KEY(day,slot,rank));
        CREATE INDEX IF NOT EXISTS distinct_cases ON outcomes(day,bucket,identity,slot);
        CREATE TABLE IF NOT EXISTS scored(slot INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS rates(bucket TEXT PRIMARY KEY,day TEXT,body TEXT);
    """)
    return db


def bucket(strategy,p):
    return strategy+":"+str(min(9,int(p*10)))


def settle(root,studies,day):
    from app.services.desk_evidence import settlement
    with closing(ledger(root)) as db,db:
        pending = studies.execute("""SELECT slot,day FROM studies WHERE close IS NOT NULL
                                 AND day<=? ORDER BY slot DESC LIMIT 2340""",(day,)).fetchall()
        if not pending:
            return
        done = {r[0] for r in db.execute("SELECT slot FROM scored WHERE slot>=?",(pending[-1][0],))}
        for slot,d in reversed([(s,d) for s,d in pending if s not in done][:80]):
            body,close,review = studies.execute("SELECT body,close,review FROM studies WHERE slot=?",(slot,)).fetchone()
            for r in json.loads(body)["rows"]:
                if r["expiry"]!=d or not r.get("stability"):
                    continue
                p = r["stability"]["live"]
                value = settlement(r,close)
                identity = json.dumps([l["symbol"] for l in r["legs"]])
                selected = json.loads(review).get("comparison") if review else None
                db.execute("INSERT OR IGNORE INTO outcomes VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (d,slot,r["rank"],bucket(r["strategy"],p),p,int(value>0),identity,value,
                     r["stability"]["stable"],int(selected==r["rank"]) if selected else None))
            db.execute("INSERT OR IGNORE INTO scored VALUES(?)",(slot,))
        marker = db.execute("SELECT day FROM rates WHERE bucket='ready'").fetchone()
        if marker==(day,) and all(s in done for s,_ in pending):
            return
        groups = defaultdict(lambda:defaultdict(list))
        seen = set()
        for d,k,p,y,identity in db.execute("""SELECT day,bucket,p,y,identity FROM outcomes
                WHERE day<? ORDER BY day,bucket,identity,slot""",(day,)):
            if (d,k,identity) in seen:
                continue
            seen.add((d,k,identity))
            groups[k][d].append((p,y))
        for key,days in groups.items():
            db.execute("INSERT OR REPLACE INTO rates VALUES(?,?,?)",(key,day,json.dumps(calibrate(days))))
        db.execute("INSERT OR REPLACE INTO rates VALUES('ready',?,'{}')",(day,))


def record(root,at,owner,rows):
    session = get_market_session(MarketCalendar.NYSE,exchange_date(at))
    if (not session or not session.market_open<=at<session.market_close or
            not (root/"enabled").is_file() or shutil.disk_usage(root).free<RESERVE):
        return
    day = str(session.session_date)
    scheduled = owner is None
    with closing(ledger(root)) as db,db:
        db.execute("DELETE FROM points WHERE at<?",(at.timestamp()-960,))
        for dest,strategy,ids,p,observed,expiry,seconds,distance,terms in rows:
            if not 0<=p<=1 or not 0<=at.timestamp()-observed<=120 or observed<session.market_open.timestamp():
                continue
            key = hashlib.sha256(json.dumps([owner,day,strategy,ids,expiry,terms]).encode()).hexdigest()
            history = db.execute("SELECT at,p FROM points WHERE k=? ORDER BY at DESC LIMIT 150",(key,)).fetchall()
            if history and observed<history[0][0]:
                continue
            if history and observed==history[0][0]:
                if p!=history[0][1]:
                    continue
            else:
                db.execute("INSERT INTO points VALUES(?,?,?)",(key,observed,p))
                history.insert(0,(observed,p))
            stats = summarize(history[::-1],seconds,distance,scheduled)
            if expiry==day and (scheduled or terms[0]==1):
                result = db.execute("SELECT body FROM rates WHERE bucket=? AND day=?",
                                    (bucket(strategy,p),day)).fetchone()
                if result:
                    stats.update(json.loads(result[0]))
            dest["stability"] = stats


def scheduled(root,at,sample,rows):
    source = {r["rank"]:r for r in sample["forecasts"]}
    batch = []
    for r in rows:
        item = source[r["rank"]]
        legs = r["legs"]
        observed = max(datetime.fromisoformat(x).timestamp() for x in
                       [sample["spot_time"]]+[l["time"] for l in item["legs"]])
        batch.append((r,r["strategy"],[l["symbol"] for l in legs],item["net_pop"],observed,
                      r["expiry"],legs[0]["t"]*31536000,
                      min(abs(l["strike"]/sample["chain"]["underlying_price"]-1) for l in legs),[1]))
    record(root,at,None,batch)
    for r in rows:
        if "stability" in r:
            r["stability"]["gap"] = r["gap"]


def live(details,result,params,owner,root=ROOT):
    from app.services.live_analysis import evidence
    if not owner or result.symbol!="QQQ":
        return
    batch = []
    for d,item,row in zip(details,result.opportunities,evidence(result)):
        plot = d["plot"]
        if not plot:
            continue
        leg = getattr(item,"opportunity",item)
        stamps = [q.quote_timestamp for q in (leg.long_quote,leg.short_quote)] if leg is not item else [item.quote_timestamp]
        observed = max(*stamps,result.quality.underlying_observation.observed_at).timestamp()
        batch.append((d,row.strategy,row.contracts,row.net_pop,observed,d["expiry"],plot["years"]*31536000,
                      min(abs(l["strike"]/result.underlying_price-1) for l in d["legs"]),
                      [params.quantity,leg.commission_cost,params.risk_free_rate,params.dividend_yield]))
    record(root,result.evaluated_at,owner,batch)


def brief(s):
    if not s:
        return None
    return [round(s[k],3) if s[k] is not None else None for k in
            ("stable","score","delta","slope","acceleration","above","calibrated")]+[int(s["drop"])]


def validation(root):
    """Only compare stable and live forecasts that have identical coverage."""
    if not (root/FILE).exists():
        return None
    from statistics import mean
    from app.services.operations import reader
    with closing(reader(root/FILE)) as db:
        n,days = db.execute("SELECT count(*),count(DISTINCT day) FROM outcomes").fetchone()
        by_day = defaultdict(list)
        seen = set()
        for day,identity,p,s,y in db.execute("""SELECT day,identity,p,stable,y FROM outcomes
                WHERE stable IS NOT NULL ORDER BY day,slot,rank"""):
            if (day,identity) in seen:
                continue
            seen.add((day,identity))
            by_day[day].append(((p-y)**2,(s-y)**2))
    def score(i):
        return mean(mean(x[i] for x in rows) for rows in by_day.values()) if by_day else None
    return dict(n=n,days=days,matched=len(seen),live=score(0),stable=score(1))


def coverage(root,now):
    """Count prior candidates due even when the following scan failed."""
    from app.services.operations import reader
    if not (root/"samples.sqlite").exists():
        return None
    with closing(reader(root/"samples.sqlite")) as db:
        last = db.execute("SELECT max(slot) FROM samples WHERE slot<=?",(int(now)//300,)).fetchone()[0]
        if last is None:
            return None
        day = exchange_date(datetime.fromtimestamp(last*300,tz=timezone.utc))
        session = get_market_session(MarketCalendar.NYSE,day)
        if not session:
            return None
        start = int(session.market_open.timestamp())//300
        end = min(int(session.market_close.timestamp())//300-1,max(last,int((now-75)//300)))
        due,matched = db.execute("""SELECT sum(a.forecasts),sum(coalesce(b.matched,0))
            FROM samples a LEFT JOIN samples b ON b.slot=a.slot+1
            WHERE a.slot>=? AND a.slot<? AND a.state='saved'""",(start,end)).fetchone()
    return dict(day=str(day),due=due or 0,matched=matched or 0)
