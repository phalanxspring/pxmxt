"""Independent automatic paper portfolios. No broker execution or account access."""
import asyncio
from contextlib import closing
from datetime import datetime,timezone
import json
import logging
import os
import shutil
import sqlite3
import time

from app.analytics.session_paper import Contract,ROOTS,STYLES,screen
from app.data.option_identity import parse_option_symbol
from app.market_calendar import MarketCalendar,get_market_session
from app.market_time import exchange_date
from app.services import ai_research as ai, history_options
from app.services.execution_evidence import cross
from app.services.exit_study import read
from app.services.position_watch import quote
from app.services.qqq_research import ROOT,RESERVE
from app.services.qqq_history import encode

FILE="automatic-paper-v1.sqlite"
LOG=logging.getLogger(__name__)


def ledger(root):
    path=root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    db=sqlite3.connect(path,timeout=2)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS scans(day TEXT,symbol TEXT,slot INTEGER,state TEXT,
            details TEXT,PRIMARY KEY(symbol,slot));
        CREATE TABLE IF NOT EXISTS trials(day TEXT,symbol TEXT,style TEXT,slot INTEGER,
            entered REAL,terms TEXT,marked REAL,net REAL,closed REAL,reason TEXT,
            PRIMARY KEY(symbol,style,slot));
        CREATE UNIQUE INDEX IF NOT EXISTS one_active ON trials(symbol,style) WHERE reason IS NULL;
        CREATE TABLE IF NOT EXISTS polls(id INTEGER PRIMARY KEY,last REAL);
    """)
    return db


def session_at(now):
    at=datetime.fromtimestamp(now,timezone.utc)
    session=get_market_session(MarketCalendar.NYSE,exchange_date(at))
    return session if session and session.market_open<=at<session.market_close else None


def ndx_chain(day):
    from app.data.providers.schwab_auth import get_schwab_client
    from app.data.providers.schwab_concurrency import schwab_request_lock
    from app.services.ticket_broker import fetch
    client=get_schwab_client()
    with schwab_request_lock():
        session=session_at(time.time())
        if not session or session.session_date!=day:
            raise ValueError("Outside session")
        return fetch(client,client.get_option_chain,"$NDX",strike_count=32,
                     include_underlying_quote=True,from_date=day,to_date=day)


def ndx_books(data,day):
    underlying=data.get("underlying") or {}
    if (data.get("symbol")!="$NDX" or underlying.get("symbol")!="$NDX"
            or data.get("status")!="SUCCESS" or data.get("isDelayed") is not False):
        raise ValueError("Invalid index chain")
    contracts=[]
    for side in ("call","put"):
        for key,strikes in data[side+"ExpDateMap"].items():
            if key.split(":")[0]!=str(day):
                continue
            for strike,group in strikes.items():
                for q in group:
                    if (q.get("optionRoot")!="NDXP" or q.get("multiplier")!=100 or
                            q.get("nonStandard") is not False or q.get("mini") is not False or
                            q.get("putCall")!=side.upper() or q.get("strikePrice")!=float(strike)
                            or q.get("settlementType") not in ("P","PM")
                            or q.get("daysToExpiration")!=0 or not q.get("volatility")):
                        continue
                    contracts.append(Contract(q["symbol"],float(strike),side,q["bid"],q["ask"],
                        q["volatility"]/100,q["quoteTimeInLong"]/1000,min(q["bidSize"],q["askSize"])))
    if not contracts:
        raise ValueError("No verified same-day PM options")
    return data["underlyingPrice"],underlying["quoteTime"]/1000,contracts


def snapshot(root,symbol,slot,day):
    if symbol=="NDX":
        return ndx_books(ndx_chain(day),day)
    if symbol!="QQQ":
        raise ValueError("Unsupported ticker")
    with closing(read(root/"samples.sqlite")) as db:
        data=ai.read_sample(db,slot)
    if not data:
        return None
    at,chain,_=history_options.parse(data)
    if int(at.timestamp())//300!=slot:
        raise ValueError("Wrong snapshot")
    contracts=[Contract(q.contract.contract_symbol,q.contract.strike,q.contract.option_type,
        q.bid,q.ask,q.implied_volatility,q.quote_timestamp.timestamp(),min(q.bid_size,q.ask_size))
        for q in chain.contracts if q.contract.expiration==day and q.contract.multiplier==100
        and q.implied_volatility and q.contract.contract_symbol.startswith("QQQ   ")]
    return chain.underlying_price,datetime.fromisoformat(data["spot_time"]).timestamp(),contracts


def prior(db,day,symbol):
    return db.execute("""SELECT style,count(*),sum(net>0),round(avg(net),2) FROM trials
        WHERE symbol=? AND day<? AND closed IS NOT NULL AND day IN
        (SELECT DISTINCT day FROM trials WHERE day<? AND symbol=? ORDER BY day DESC LIMIT 20)
        GROUP BY style""",(symbol,day,day,symbol)).fetchall()


def finish(db,day,symbol,slot,best,answers,now,end):
    decisions={}
    with db:
        for style,x in best.items():
            state=answers.get(style,"no review")
            if state=="include":
                if now>=end-1200 or not 0<=now-x["oldest"]<=15:
                    state="expired signal"
                elif db.execute("""INSERT OR IGNORE INTO trials(day,symbol,style,slot,entered,terms)
                        VALUES(?,?,?,?,?,?)""",(day,symbol,style,slot,now,encode(x))).rowcount:
                    state="entered"
                else:
                    state="already open"
            decisions[style]=state
        state="reviewed" if answers else "no model review" if best else "no eligible candidates"
        db.execute("UPDATE scans SET state=?,details=? WHERE symbol=? AND slot=?",
                   (state,encode(decisions),symbol,slot))


async def scan(root,symbol,session,slot):
    day=str(session.session_date)
    with closing(ledger(root)) as db:
        if db.execute("SELECT 1 FROM scans WHERE symbol=? AND slot=?",(symbol,slot)).fetchone():
            return
        if symbol=="QQQ" and time.time()%300<75:
            if not (root/"samples.sqlite").exists():
                return
            with closing(read(root/"samples.sqlite")) as src:
                if not src.execute("SELECT 1 FROM samples WHERE slot=? AND payload IS NOT NULL",(slot,)).fetchone():
                    return
        with db:
            if not db.execute("INSERT OR IGNORE INTO scans VALUES(?,?,?,'interrupted',NULL)",
                              (day,symbol,slot)).rowcount:
                return
        try:
            data=await asyncio.to_thread(snapshot,root,symbol,slot,session.session_date)
            if not data:
                raise ValueError("Missing sample")
            best=await asyncio.to_thread(screen,symbol,session,time.time(),*data)
        except Exception as exc:
            with db:
                db.execute("UPDATE scans SET state=? WHERE symbol=? AND slot=?",
                           ("data unavailable · "+type(exc).__name__,symbol,slot))
            return
        answers={}
        if best and not (root/"pause-ai").exists():
            metrics={k:{m:x[m] for m in ("risk","gain","pop","ev","cost","stop","target")}
                     for k,x in best.items()}
            try:
                answers=await ai.ask("comparison",
                    "Classify independent low-maintenance 0DTE simulation candidates only. "
                    "Include for study or skip for risk. POP is modeled expiry probability. "
                    "EV includes cost. Prior rows are strategy, closed trials, wins and mean net dollars. "
                    "Small samples are uncertain. Never authorize real trades.",
                    dict(ticker=symbol,metrics=metrics,prior=prior(db,day,symbol)),
                    {k:ai.option(["include","skip"]) for k in best})
            except Exception:
                pass
        if (root/"pause-auto-paper").exists() or (root/"pause-ai").exists():
            answers={}
        finish(db,day,symbol,slot,best,answers,time.time(),session.market_close.timestamp())


def fetch_books(names):
    from app.data.providers.schwab_auth import get_schwab_client
    from app.data.providers.schwab_concurrency import schwab_request_lock
    from app.services.ticket_broker import fetch
    client=get_schwab_client()
    with schwab_request_lock():
        session=session_at(time.time())
        if not session or not 1<=len(names)<=32:
            return {}
        for name in names:
            identity=parse_option_symbol(name)
            if identity.root not in ROOTS.values() or identity.expiration!=session.session_date:
                return {}
        return fetch(client,client.get_quotes,names)


def update(db,positions,raw,now,end):
    when=datetime.fromtimestamp(now,timezone.utc)
    if now>=end:
        return
    with db:
        for rowid,entered,terms in positions:
            x=json.loads(terms)
            legs=x["legs"]
            books={}
            for name,_ in legs:
                q=quote(raw,name,when)
                if (q and q["fresh"] and now-q["at"]<=15 and (q["bid_size"] or 0)>=1
                        and (q["ask_size"] or 0)>=1):
                    books[name]=[q["at"],q["bid"],q["ask"]]
            close=cross(legs,books,False,entered)
            if close is None:
                continue
            net=round(x["cash"]+close-x["cost"],2)
            reason=("session close" if now>=end-900 else "protective stop" if net<=-x["stop"]
                    else "profit target" if net>=x["target"] else None)
            db.execute("""UPDATE trials SET marked=?,net=?,closed=?,reason=?
                WHERE rowid=? AND reason IS NULL""",(now,net,now if reason else None,reason,rowid))


def watch(root,now,fetch=fetch_books,clock=time.time):
    session=session_at(now)
    day=str(exchange_date(datetime.fromtimestamp(now,timezone.utc)))
    with closing(ledger(root)) as db:
        with db:
            db.execute("""UPDATE trials SET reason='unresolved' WHERE reason IS NULL
                AND (day<? OR (day=? AND ?))""",(day,day,session is None))
        if not session:
            return
        positions=db.execute("SELECT rowid,entered,terms FROM trials WHERE day=? AND reason IS NULL",
                             (day,)).fetchall()
        if not positions:
            return
        with db:
            if not db.execute("""INSERT INTO polls VALUES(1,?) ON CONFLICT(id)
                DO UPDATE SET last=excluded.last WHERE last<=excluded.last-15""",(now,)).rowcount:
                return
        names=sorted({n for _,_,raw in positions for n,_ in json.loads(raw)["legs"]})
        raw=fetch(names)
        update(db,positions,raw,clock(),session.market_close.timestamp())


async def worker(root,symbol):
    while True:
        delay=3
        try:
            now=time.time()
            session=session_at(now)
            if symbol is None:
                if session or (root/FILE).exists():
                    await asyncio.to_thread(watch,root,now)
                delay=2 if session else 60
            elif not session:
                delay=15
            elif ((root/"enabled").is_file() and not (root/"pause-auto-paper").exists()
                  and shutil.disk_usage(root).free>RESERVE and now<session.market_close.timestamp()-1200
                  and 15<=now%300<90):
                await scan(root,symbol,session,int(now)//300)
        except Exception as exc:
            LOG.warning("Paper simulation unavailable (%s)",type(exc).__name__)
        await asyncio.sleep(delay)


async def run(root=ROOT):
    async with asyncio.TaskGroup() as group:
        for symbol in (*ROOTS,None):
            group.create_task(worker(root,symbol))


def report(root,requested=None):
    available=(root/"enabled").is_file() and not (root/"pause-auto-paper").exists()
    result=dict(enabled=available,days=[],day=None,rows=[],trades=[],scans=[],net=0,
                qwen=bool(os.getenv("DASHBOARD_QWEN_HOST")) and not (root/"pause-ai").exists())
    if not (root/FILE).exists():
        return result
    with closing(read(root/FILE)) as db:
        days=[r[0] for r in db.execute("SELECT DISTINCT day FROM scans ORDER BY day DESC LIMIT 90")]
        if not days:
            return result
        day=requested if requested in days else days[0]
        result.update(days=days,day=day)
        for symbol in ROOTS:
            scans=db.execute("SELECT state,details FROM scans WHERE day=? AND symbol=? ORDER BY slot DESC",
                             (day,symbol)).fetchall()
            result["scans"].append([symbol,len(scans),scans[0][0] if scans else "waiting",
                                     sum(s.startswith("data unavailable") for s,_ in scans)])
            decisions=[json.loads(raw) for _,raw in scans if raw]
            for style in STYLES:
                trades=db.execute("""SELECT entered,terms,marked,net,closed,reason FROM trials
                    WHERE symbol=? AND style=? AND day=? ORDER BY entered DESC""",(symbol,style,day)).fetchall()
                closed=[r[3] for r in trades if r[4] is not None]
                wins=sum(x>0 for x in closed)
                result["net"]+=sum(closed)
                result["rows"].append(dict(symbol=symbol,strategy=style,
                    eligible=sum(style in d for d in decisions),entries=len(trades),
                    wins=wins,losses=sum(x<0 for x in closed),flat=closed.count(0),
                    rate=wins/len(closed) if closed else None,net=round(sum(closed),2),
                    active=sum(r[5] is None for r in trades),unresolved=sum(r[5]=="unresolved" for r in trades),
                    last=next((d[style] for d in decisions if style in d),"observation only"
                               if style=="short_call" else "no match")))
                for entered,raw,marked,net,exit_at,reason in trades:
                    x=json.loads(raw)
                    result["trades"].append(dict(symbol=symbol,strategy=style,entered=entered,
                        legs=x["legs"],cash=x["cash"],fees=x["cost"],pop=x["pop"],ev=x["ev"],
                        stop=x["stop"],target=x["target"],marked=marked,net=net,closed=exit_at,
                        reason=reason or "open"))
        result["trades"].sort(key=lambda x:-x["entered"])
        result["net"]=round(result["net"],2)
        return result
