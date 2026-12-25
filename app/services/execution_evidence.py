"""Private, bounded research evidence. No brokerage client or trading routes."""
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timezone
import json
import math
import os
import shutil
import sqlite3
from statistics import mean

from app.market_calendar import MarketCalendar, get_market_session
from app.services import history_options, qqq_history
from app.services.exit_study import read
from app.services.qqq_research import RESERVE

FILE = "execution-evidence-v1.sqlite"
RETENTION = 30*86400
HORIZONS = (5,15,30,60)


def open_store(root):
    path = root/FILE
    os.close(os.open(path,os.O_CREAT | os.O_WRONLY,0o600))
    db = sqlite3.connect(path,timeout=1)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS validation(id INTEGER PRIMARY KEY,body TEXT);
        CREATE TABLE IF NOT EXISTS seconds(at INTEGER PRIMARY KEY,body TEXT);
        CREATE TABLE IF NOT EXISTS sessions(day TEXT PRIMARY KEY,n INTEGER,last INTEGER,
            body TEXT,metrics TEXT,review TEXT);
    """)
    return db


def capture(monitor,now):
    # Last update per second. Omitted fields mean unavailable, never carry stale quotes.
    result = {}
    for symbol in ("QQQ",*monitor.research_names[:6]):
        if symbol!="QQQ" and not symbol.startswith("QQQ   "):
            continue
        points = monitor.books.get(symbol)
        if points and 0<=now-points[-1][0]<1:
            result[symbol] = points[-1]
    for symbol in ("/NQ","/ES"):
        points = monitor.futures.get(symbol)
        if points and 0<=now-points[-1][0]<1:
            at,mid,_ = points[-1]
            result[symbol] = (at,mid)
    return int(now),qqq_history.encode(result)


def flush(root,batch,now):
    if not batch or shutil.disk_usage(root).free<=RESERVE:
        return
    with closing(open_store(root)) as db,db:
        db.execute("DELETE FROM seconds WHERE at<?",(now-RETENTION,))
        db.executemany("INSERT OR IGNORE INTO seconds VALUES(?,?)",batch)


def book(at,chain):
    quotes = {}
    for q in chain.contracts:
        name=q.contract.contract_symbol
        if name in quotes:
            raise ValueError("Duplicate symbol")
        if (q.contract.underlying_symbol=="QQQ" and q.contract.multiplier==100
                and 0<q.bid<=q.ask and (q.bid_size or 0)>0 and (q.ask_size or 0)>0
                and 0<=(at-q.quote_timestamp).total_seconds()<=15):
            quotes[name]=(q.quote_timestamp.timestamp(),q.bid,q.ask)
    return quotes


def cross(legs,quotes,opening,after=0,skew=2):
    """Signed dollar cash flow at displayed prices, one unit per leg."""
    if not 1<=len(legs)<=2 or len({name for name,_ in legs})!=len(legs):
        return None
    times=[]
    cash=0
    for name,side in legs:
        if name not in quotes or side not in (-1,1):
            return None
        stamp,bid,ask=quotes[name][:3]
        if not (after<stamp<math.inf and 0<bid<=ask<math.inf):
            return None
        times.append(stamp)
        sign=side if opening else -side
        cash-=sign*(ask if sign==1 else bid)
    if max(times)-min(times)<=skew:
        return round(cash*100,4)


def fast_path(t,legs,fee,seconds):
    # Displayed Nasdaq books only. Require leg observations strictly after signal.
    opened=None
    last=None
    for k in range(int(t)+1,int(t)+61):
        quotes=seconds.get(k,{})
        if opened is None:
            if k>t+3:
                return None
            cash=cross(legs,quotes,True,t,.25)
            if cash is not None:
                opened=(k,cash)
        else:
            first,credit=opened
            closing=cross(legs,quotes,False,first+1,.25)
            if closing is not None:
                last=k-first
                net=round(credit+closing-fee,2)
                if net>=0:
                    return [k-first,net]
    return [last,None] if last is not None else None


def evaluate(day,records,seconds):
    """Retain all scheduled forecasts, including unobservable outcomes."""
    session=get_market_session(MarketCalendar.NYSE,date.fromisoformat(day))
    items=[]
    for at,chain,rows in records:
        if (not session or not session.market_open<=at<session.market_close
                or chain.underlying_symbol!="QQQ" or items and at.timestamp()<=items[-1][0]):
            raise ValueError("Invalid replay clock")
        items.append((at.timestamp(),chain.underlying_price,book(at,chain),rows))
    evidence=[]
    for i,(t,spot,quotes,rows) in enumerate(items):
        move=spot/items[0][1]-1
        regime="up" if move>=.005 else "down" if move<=-.005 else "quiet"
        for r in rows:
            legs=[(leg["id"],leg["side"]) for leg in r["legs"]]
            fee=round(2*r["commission"]+2*len(legs),2)
            if fee<0 or not math.isfinite(fee) or not 0<=r["net_pop"]<=1:
                raise ValueError("Invalid economics")
            entry=cross(legs,quotes,True)
            path={}
            if entry is not None:
                for u,_,later,_ in items[i+1:]:
                    if u-t>3630:
                        break
                    h=round((u-t)/60)
                    if h not in HORIZONS or abs(u-t-h*60)>30:
                        continue
                    exit_cash=cross(legs,later,False,t)
                    if exit_cash is not None:
                        path[str(h)]=round(entry+exit_cash-fee,2)
            evidence.append(dict(at=t,rank=r["rank"],strategy=r["strategy"],legs=legs,
                regime=regime,pop=r["net_pop"],ev=r["expected_net_pnl"],risk=r["maximum_loss"],
                credit=entry,cost=fee,path=path,fast=fast_path(t,legs,fee,seconds) if seconds else None))
    return evidence


def summarize(rows):
    out=dict(forecasts=len(rows),quoted=sum(x["credit"] is not None for x in rows),
             fast_matches=sum(x["fast"] is not None for x in rows),
             recovered=sum(x["fast"] is not None and x["fast"][1] is not None for x in rows),exits={})
    for h in HORIZONS:
        pnl=[r["path"][str(h)] for r in rows if str(h) in r["path"]]
        if pnl:
            out["exits"][str(h)]=[len(pnl),round(mean(pnl),2),min(pnl),sum(v>0 for v in pnl)]
    return out


def validate(days):
    # Score each decision before adding that day's outcomes to the training set.
    prior=defaultdict(list)
    pairs=[]
    eligible_slots=0
    skipped=0
    for day in sorted(days):
        rows=days[day]
        groups=defaultdict(list)
        for r in rows:
            groups[r["at"]].append(r)
        local=defaultdict(list)
        comparisons=[]
        for group in groups.values():
            def key(r):
                return r["strategy"],r["regime"],int(r["pop"]*10)
            baseline=min(group,key=lambda r:r["rank"])
            eligible=[r for r in group if r["credit"] is not None and r["ev"]>0
                      and 0<r["risk"]<=500 and len(prior[key(r)])>=3]
            if eligible:
                eligible_slots+=1
                pick=max(eligible,key=lambda r:(mean(prior[key(r)])/r["risk"],-r["rank"]))
                a=baseline["path"].get("15")
                b=pick["path"].get("15") if mean(prior[key(pick)])>0 else 0
                if a is not None and b is not None:
                    skipped+=int(mean(prior[key(pick)])<=0)
                    comparisons.append((a,b))
            for r in group:
                if "15" in r["path"]:
                    local[key(r)].append(r["path"]["15"])
        if comparisons:
            pairs.append([len(comparisons),mean(a for a,b in comparisons),mean(b for a,b in comparisons)])
        for k,values in local.items():
            prior[k].append(mean(values))
    return dict(days=len(pairs),skipped=skipped,eligible=eligible_slots,paired=sum(p[0] for p in pairs),
                baseline=round(mean(p[1] for p in pairs),2) if pairs else None,
                challenger=round(mean(p[2] for p in pairs),2) if pairs else None)


def step(root,now):
    end=qqq_history.target(now)
    if not end or not (root/"samples.sqlite").exists():
        return 300
    with closing(read(root/"samples.sqlite")) as src:
        dates=src.execute("""SELECT substr(attempted,1,10),count(*),max(slot) FROM samples
            WHERE payload IS NOT NULL AND substr(attempted,1,10)<=?
            GROUP BY 1 ORDER BY 1 DESC LIMIT 190""",(str(end),)).fetchall()
    with closing(open_store(root)) as db:
        with db:
            db.execute("DELETE FROM seconds WHERE at<?",(now.timestamp()-RETENTION,))
        for day,n,last in dates:
            if db.execute("SELECT 1 FROM sessions WHERE day=? AND n=? AND last=?",(day,n,last)).fetchone():
                continue
            start=datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()
            seconds={t:json.loads(raw) for t,raw in db.execute(
                "SELECT at,body FROM seconds WHERE at>=? AND at<?",(start,start+86400))}
            rows=evaluate(day,history_options.samples(root,day),seconds)
            with db:
                db.execute("INSERT OR REPLACE INTO sessions VALUES(?,?,?,?,?,NULL)",
                    (day,n,last,qqq_history.encode(rows),qqq_history.encode(summarize(rows))))
                db.execute("DELETE FROM validation WHERE id=1")
            return 4
        if not db.execute("SELECT 1 FROM validation WHERE id=1").fetchone():
            days={d:json.loads(raw) for d,raw in db.execute(
                "SELECT day,body FROM sessions ORDER BY day DESC LIMIT 20")}
            with db:
                db.execute("INSERT OR REPLACE INTO validation VALUES(1,?)",
                           (qqq_history.encode(validate(days)),))
    return 900


def report(root):
    if not (root/FILE).exists():
        return None
    try:
        with closing(read(root/FILE)) as db:
            records=db.execute("SELECT day,metrics,review FROM sessions ORDER BY day DESC LIMIT 190").fetchall()
            latest=db.execute("SELECT at FROM seconds ORDER BY at DESC LIMIT 1").fetchone()
            if not records:
                return None
            metrics=[json.loads(r[1]) for r in records]
            result={key:sum(m[key] for m in metrics) for key in ("forecasts","quoted","recovered","fast_matches")}
            exits=[]
            for h in HORIZONS:
                trials=[m["exits"][str(h)] for m in metrics if str(h) in m["exits"]]
                if trials:
                    n=sum(x[0] for x in trials)
                    exits.append([h,n,sum(x[3] for x in trials)/n,
                                  round(sum(x[0]*x[1] for x in trials)/n,2),min(x[2] for x in trials)])
            row=db.execute("SELECT body FROM validation WHERE id=1").fetchone()
            from app.services import pop_history
            calibration=pop_history.validation(root)
            return dict(**result,calibration=calibration,days=len(records),end=records[0][0],exits=exits,
                        validation=json.loads(row[0]) if row else None,
                        pending=sum(not r[2] for r in records),last=latest and latest[0],
                        review=json.loads(records[0][2]) if records[0][2] else None)
    except (sqlite3.Error,ValueError,OSError):
        return None


async def review(root):
    from app.services import ai_research as ai
    from app.services.model_scheduler import scheduler
    if (not (root/FILE).exists() or not os.getenv("DASHBOARD_QWEN_HOST")
            or qqq_history.target(datetime.now(timezone.utc)) is None or (root/"pause-ai").exists()
            or scheduler.pending or scheduler.active.total()):
        return 180
    with closing(open_store(root)) as db:
        row=db.execute("SELECT day,metrics FROM sessions WHERE review IS NULL ORDER BY day LIMIT 1").fetchone()
        if row:
            prior=[json.loads(r[0])["concern"] for r in db.execute(
                "SELECT review FROM sessions WHERE day<? AND review IS NOT NULL ORDER BY day DESC LIMIT 5",
                (row[0],))]
            answer=await ai.ask("history_review",
                "Review one completed QQQ day. Quoted is the number with fresh displayed entry books. "
                "Exits by minute are [matched count,mean net dollars,worst dollars,positive count]. "
                "Recovered counts observed nonnegative crossings in a separate one-second sample. "
                "Missing observations are unknown. Overlapping trials are dependent. "
                "Flag the strongest objection to using this evidence. Never recommend an order.",
                dict(**json.loads(row[1]),prior_audit_concerns=prior),dict(concern=ai.option(["coverage","losses","dependence","uncertain"])))
            with db:
                db.execute("UPDATE sessions SET review=? WHERE day=? AND metrics=? AND review IS NULL",
                           (qqq_history.encode(answer),*row))
    return 180
