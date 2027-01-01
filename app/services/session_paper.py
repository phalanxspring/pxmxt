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

from app.services import market_http_errors as market_http

from app.analytics.session_paper import Contract,ROOTS,STYLES,screen,impact,scenario
from app.data.option_identity import parse_option_symbol
from app.market_calendar import MarketCalendar,get_market_session
from app.market_time import exchange_date
from app.services import paper_limits, ai_research as ai, history_options, fill_history
from app.services.execution_evidence import cross
from app.services.exit_study import read
from app.services.position_watch import quote
from app.services.qqq_research import ROOT,RESERVE
from app.services.qqq_history import encode

FILE="automatic-paper-v1.sqlite"
LOG=logging.getLogger(__name__)


STUDY="qqq-managed-v1.sqlite"


def ledger(root,filename=FILE):
    path=root/filename
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    db=sqlite3.connect(path,timeout=2)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS scans(day TEXT,symbol TEXT,slot INTEGER,state TEXT,
            details TEXT,PRIMARY KEY(symbol,slot));
        CREATE TABLE IF NOT EXISTS trials(day TEXT,symbol TEXT,style TEXT,slot INTEGER,
            entered REAL,terms TEXT,marked REAL,net REAL,closed REAL,reason TEXT,
            PRIMARY KEY(symbol,style,slot));
        CREATE UNIQUE INDEX IF NOT EXISTS one_active ON trials(symbol,style) WHERE reason IS NULL;
        CREATE TABLE IF NOT EXISTS signals(day TEXT,symbol TEXT,style TEXT,slot INTEGER,
            decided REAL,terms TEXT,state TEXT,PRIMARY KEY(symbol,style,slot));
        CREATE UNIQUE INDEX IF NOT EXISTS waiting ON signals(symbol,style) WHERE state='pending';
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


def ndx_quote(day):
    """One standalone index read, outside the chain retry loop."""
    from app.data.providers.schwab_auth import get_schwab_client
    from app.data.providers.schwab_concurrency import schwab_request_lock
    from app.services.ticket_broker import fetch
    client=get_schwab_client()
    with schwab_request_lock():
        session=session_at(time.time())
        if not session or session.session_date!=day:
            raise ValueError("Outside session")
        return fetch(client,client.get_quote,"$NDX")


def index_tick(price,stamp,now,opening):
    if type(price) not in (int,float) or not 0<price<float("inf"):
        return "invalid price"
    if type(stamp) not in (int,float) or not 0<stamp<float("inf"):
        return "missing timestamp"
    if stamp>now:
        return "future timestamp"
    if stamp<opening or now-stamp>15:
        return "stale timestamp"
    return "verified"


def verified_index(root,session,slot,data,audit):
    price,at,contracts=data
    now=time.time()
    opening=session.market_open.timestamp()
    audit["chain_spot"]=index_tick(price,at,now,opening)
    if audit["chain_spot"]=="verified":
        audit["spot_source"]="chain"
        return data
    if (int(now)//300!=slot or now>=min(slot*300+90,session.market_close.timestamp()-1200)
            or not (root/"enabled").is_file() or (root/"pause-auto-paper").exists()):
        return 0,0,contracts
    audit["quote_check"]="request failed"
    payload=ndx_quote(session.session_date)
    item=payload.get("$NDX") or {}
    if item.get("symbol")!="$NDX" or item.get("assetMainType")!="INDEX":
        audit["quote_check"]="unverified index identity"
        return 0,0,contracts
    if item.get("realtime") is not True or item.get("delayed") is True:
        audit["quote_check"]="delayed or unverified"
        return 0,0,contracts
    quote=item.get("quote") or {}
    price=quote.get("lastPrice")
    ms=quote.get("tradeTime")
    stamp=ms/1000 if type(ms) in (int,float) else None
    audit["quote_check"]=index_tick(price,stamp,time.time(),opening)
    if audit["quote_check"]!="verified":
        return 0,0,contracts
    audit["spot_source"]="index last"
    return price,stamp,contracts


def ndx_books(data,day,*,dte=0,audit=None):
    underlying=data.get("underlying") or {}
    if (data.get("symbol")!="$NDX" or underlying.get("symbol")!="$NDX"
            or data.get("status")!="SUCCESS" or data.get("isDelayed") is not False):
        raise ValueError("Invalid index chain")
    contracts=[]
    metadata={}
    if audit is not None:
        audit["metadata"]=metadata
    for side in ("call","put"):
        for key,strikes in data[side+"ExpDateMap"].items():
            if key.split(":")[0]!=str(day):
                continue
            for strike,group in strikes.items():
                for q in group:
                    reject=None
                    if q.get("optionRoot")!="NDXP" or q.get("settlementType") not in ("P","PM"):
                        reject="root or settlement"
                    elif q.get("multiplier")!=100 or q.get("nonStandard") is not False or q.get("mini") is not False:
                        reject="nonstandard terms"
                    elif q.get("putCall")!=side.upper() or q.get("strikePrice")!=float(strike):
                        reject="side or strike"
                    elif q.get("daysToExpiration")!=dte:
                        reject="expiration mismatch"
                    elif not q.get("volatility"):
                        reject="missing volatility"
                    if reject:
                        metadata[reject]=metadata.get(reject,0)+1
                        continue
                    contracts.append(Contract(q["symbol"],float(strike),side,q["bid"],q["ask"],
                        q["volatility"]/100,q["quoteTimeInLong"]/1000,min(q["bidSize"],q["askSize"])))
    if not contracts:
        raise ValueError("No verified same-day PM options")
    ms=underlying.get("quoteTime")
    return data.get("underlyingPrice"),ms/1000 if type(ms) in (int,float) else 0,contracts


class _RateLimitedSample(ValueError):
    """The scheduled QQQ collector already received a rate limit for this slot."""


def snapshot(root,symbol,slot,day,audit=None):
    if symbol=="NDX":
        return ndx_books(ndx_chain(day),day,audit=audit)
    if symbol!="QQQ":
        raise ValueError("Unsupported ticker")
    with closing(read(root/"samples.sqlite")) as db:
        data=ai.read_sample(db,slot)
        if not data and db.execute(
            "SELECT 1 FROM samples WHERE slot=? AND payload IS NULL AND state=?",
            (slot,"scan rejected 502 · upstream HTTP 429"),
        ).fetchone():
            raise _RateLimitedSample()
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


def finish(db,day,symbol,slot,best,answers,now,end,*,audit=None):
    decisions={} if audit is None else {"_index":audit}
    with db:
        for style,x in best.items():
            state=answers.get(style,"no review")
            if state=="include":
                if now>=end-1200 or not 0<=now-x["oldest"]<=15:
                    state="expired signal"
                elif db.execute("""INSERT OR IGNORE INTO signals
                        SELECT ?,?,?,?,?,?,'pending' WHERE NOT EXISTS
                        (SELECT 1 FROM trials WHERE symbol=? AND style=? AND reason IS NULL)""",
                        (day,symbol,style,slot,now,encode(x),symbol,style)).rowcount:
                    state="pending"
                else:
                    state="already active"
            decisions[style]=state
        state="reviewed" if answers else "no model review" if best else "no eligible candidates"
        db.execute("UPDATE scans SET state=?,details=? WHERE symbol=? AND slot=?",
                   (state,encode(decisions),symbol,slot))


async def index_snapshot(root, session, slot, audit):
    """One retry outside the client lock, within the original scan window."""
    day=session.session_date
    try:
        return await asyncio.to_thread(snapshot,root,"NDX",slot,day,audit)
    except market_http.STATUS as exc:
        status=exc.response.status_code
        if status not in (408,500,502,503,504):
            raise
        delay=exc.response.headers.get("retry-after","2").strip()
        if not delay.isascii() or not delay.isdecimal() or len(delay)>2 or int(delay)>8:
            raise
        wait=max(2,int(delay))
        deadline=min(slot*300+90,session.market_close.timestamp()-1200)
        if time.time()+wait>=deadline:
            raise
        await asyncio.sleep(wait)
        if (time.time()>=deadline or not (root/"enabled").is_file()
                or (root/"pause-auto-paper").exists()):
            raise
        audit["retry_after_http"]=status
    return await asyncio.to_thread(snapshot,root,"NDX",slot,day,audit)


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
        from app.services import managed_policy
        pool={} if symbol=="QQQ" and session.session_date>=managed_policy.START else None
        audit={} if symbol=="NDX" else None
        try:
            if audit is not None:
                data=await index_snapshot(root,session,slot,audit)
                if data:
                    data=await asyncio.to_thread(verified_index,root,session,slot,data,audit)
            else:
                data=await asyncio.to_thread(snapshot,root,symbol,slot,session.session_date)
            if not data:
                raise ValueError("Missing sample")
            evaluated=time.time()
            best=await asyncio.to_thread(screen,symbol,session,evaluated,*data,audit=audit,**({"pool":pool} if pool is not None else {}))
            if audit is not None:
                audit["strategies"]=len(best)
        except Exception as exc:
            category="HTTP 429" if isinstance(exc,_RateLimitedSample) else type(exc).__name__
            if audit is not None and isinstance(exc,market_http.STATUS):
                category=f"HTTP {exc.response.status_code}"
            with db:
                db.execute("UPDATE scans SET state=?,details=? WHERE symbol=? AND slot=?",
                           ("data unavailable · "+category,encode({"_index":audit}) if audit else None,
                            symbol,slot))
            return
        answers={}
        history={}
        context=None
        if best and not (root/"pause-ai").exists():
            metrics={k:{m:x[m] for m in ("risk","gain","pop","ev","cost","stop","target")}
                     for k,x in best.items()}
            try:
                history=fill_history.profiles(db,symbol,day)
                history={k:history[k] for k in best if k in history}
                for k,profile in history.items():
                    best[k]["execution_history"]=profile
                instruction=(
                    "Classify independent low-maintenance 0DTE simulation candidates only. "
                    "Include for study or skip for risk. POP is modeled expiry probability. "
                    "EV includes cost. Prior rows are strategy, closed trials, wins and mean net dollars. "
                    "Small samples are uncertain. Never authorize real trades." + (fill_history.GUIDE if history else ""))
                payload=dict(ticker=symbol,metrics=metrics,prior=prior(db,day,symbol),execution_history=history)
                regime="unknown"
                if symbol=="QQQ":
                    from app.services import managed_study
                    regime,memory=await asyncio.to_thread(managed_study.retrieve,root,session,slot,best)
                    if memory:
                        payload["matched_prior"]=memory
                        instruction+=managed_study.GUIDE
                fields={k:ai.option(["include","skip"]) for k in best}
                if symbol=="QQQ":
                    from app.services import flow_context,flow_stream
                    now=time.time()
                    context=await asyncio.to_thread(flow_context.evidence,root,now,flow_stream.context(now))
                    if context and not 0<=time.time()-context["at"]<=15:
                        context=None
                answers=await ai.ask("comparison",instruction+(flow_context.CAUTION if context else ""),
                    dict(payload,qqq_analogues=flow_context.caution(context)) if context else payload,fields)
            except Exception:
                pass
        if (root/"pause-auto-paper").exists() or (root/"pause-ai").exists():
            answers={}
        if audit is not None:
            audit["verdicts"]={style:answers[style] for style in best
                               if answers.get(style) in ("include","skip")}
        finish(db,day,symbol,slot,best,answers,time.time(),session.market_close.timestamp(),audit=audit)
        # The paper decision is already committed. Never wait on research I/O.
        try:
            from app.services.scan_evidence import capture
            asyncio.get_running_loop().run_in_executor(
                None, capture, root, symbol, slot, evaluated, data, best, answers)
        except Exception as exc:
            LOG.warning("Scan capture skipped (%s)", type(exc).__name__)
        if answers and symbol=="QQQ" and payload.get("matched_prior"):
            from app.services import managed_status
            await asyncio.to_thread(managed_status.record,root,"paper",
                [item for style,item in payload["matched_prior"].items()
                 if answers.get(style) in ("include","skip")])
        pair=None
        if context and answers:
            from app.services import flow_pairs
            try:
                pair=await flow_pairs.compare(root,slot,day,context,best,answers,instruction,payload,fields)
            except Exception as exc:
                LOG.warning("Fixed comparison unavailable (%s)",type(exc).__name__)
        if pool is not None:
            try:
                await managed_policy.run(root,session,slot,pool,context,history)
            except Exception as exc:
                LOG.warning("Managed policy unavailable (%s)",type(exc).__name__)
        elif pair:
            await asyncio.to_thread(managed_study.start,root,session,slot,best,(answers,*pair),
                                    regime,time.time(),payload.get("matched_prior",{}))
        if pair:
            try:
                from app.services import profit_review
                await profit_review.review(root,session,slot,best,history)
            except Exception as exc:
                LOG.warning("QQQ profit review unavailable (%s)",type(exc).__name__)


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


def active(db,day):
    return db.execute("""SELECT terms FROM trials WHERE day=? AND reason IS NULL
        UNION ALL SELECT terms FROM signals WHERE day=? AND state='pending'""",(day,day)).fetchall()


def names_for(db,day,root=None):
    names={n for raw, in active(db,day) for n,_ in json.loads(raw)["legs"]}
    if root and (root/STUDY).is_file():
        try:
            with closing(read(root/STUDY)) as study:
                extra={n for raw, in active(study,day) for n,_ in json.loads(raw)["legs"]}
            if len(names|extra)<=32:
                names.update(extra)
        except (OSError,sqlite3.Error,KeyError,TypeError,ValueError):
            LOG.warning("Managed study quote selection unavailable")
    return sorted(names)


def books_for(x,raw,now,stream):
    when=datetime.fromtimestamp(now,timezone.utc)
    books={}
    for name,_ in x["legs"]:
        q=quote(raw,name,when)
        if not q or not q["fresh"] or now-q["at"]>(2 if stream else 5):
            return {}
        size=min(q["bid_size"] or 0,q["ask_size"] or 0)
        if size<1:
            return {}
        books[name]=[q["at"],q["bid"],q["ask"],size]
    return books


def reprice(x,books,now,end):
    sides={}
    for (name,side),iv in zip(x["legs"],x["ivs"],strict=True):
        t,b,a,size=books[name]
        identity=parse_option_symbol(name)
        if a-b>.075*(a+b):
            return None
        sides[side]=Contract(name,float(identity.strike),identity.option_type,b,a,iv,t,size)
    try:
        return scenario(x["strategy"],sides.get(1),sides.get(-1),x["spot"],end-now)
    except (ArithmeticError,ValueError):
        return None


def event(root,raw,now,source):
    session=session_at(now)
    if not session:
        return
    day=str(session.session_date)
    end=session.market_close.timestamp()
    apply_event(root,raw,now,source,day,end,FILE)
    if (root/STUDY).is_file():
        apply_event(root,raw,now,source,day,end,STUDY)


def apply_event(root,raw,now,source,day,end,filename):
    stream=source=="stream"
    skew=.25 if stream else 2
    with closing(ledger(root,filename)) as db,paper_limits.LOCK,db:
        db.execute("BEGIN IMMEDIATE")
        pending=db.execute("""SELECT rowid,symbol,style,slot,decided,terms FROM signals
            WHERE day=? AND state='pending'""",(day,)).fetchall()
        for key,symbol,style,slot,decided,terms in pending:
            x=json.loads(terms)
            state="expired signal"
            if (now<end-1200 and now-x["oldest"]<=15 and not (root/"pause-auto-paper").exists()
                    and not (root/"pause-ai").exists() and (root/"enabled").is_file()):
                books=books_for(x,raw,now,stream)
                cash=cross(x["legs"],books,True,decided+.25,skew)
                if cash is None:
                    continue
                y=reprice(x,books,now,end)
                state="failed recheck"
                if (y and filename==STUDY and symbol=="control"
                        and "managed_pick" in x and y["ev"]<=0):
                    y=None
                if y:
                    blocked=paper_limits.block(root,db,day,symbol,style,y["risk"],filename==STUDY)
                    if blocked:
                        db.execute("UPDATE signals SET state=? WHERE rowid=?",(blocked,key))
                        continue
                    y.update(entry_source=source,entry_delay=round(now-decided,3),
                             entry_drift=round(x["cash"]-cash,2),entry_books=books)
                    state="entered" if db.execute("""INSERT OR IGNORE INTO trials
                        (day,symbol,style,slot,entered,terms) VALUES(?,?,?,?,?,?)""",
                        (day,symbol,style,slot,now,encode(y))).rowcount else "already active"
            db.execute("UPDATE signals SET state=? WHERE rowid=?",(state,key))
        positions=db.execute("""SELECT rowid,entered,terms,marked FROM trials
            WHERE day=? AND reason IS NULL""",(day,)).fetchall()
        for key,entered,terms,marked in positions:
            x=json.loads(terms)
            if now<entered or marked and now<=marked:
                continue
            books=books_for(x,raw,now,stream)
            after=x["trigger"]+.25 if "trigger" in x else entered
            close=cross(x["legs"],books,False,after,skew)
            if close is None or any(v[0]<x.get("times",{}).get(n,0) for n,v in books.items()):
                continue
            times={n:v[0] for n,v in books.items()}
            if times==x.get("times"):
                continue
            x["times"]=times
            opening=x.setdefault("opening_cost",x["cost"]/2)
            x["cost"]=round(opening+sum(.65+impact(b,a,size) for _,b,a,size in books.values()),2)
            net=round(x["cash"]+close-x["cost"],2)
            reason=x.get("exit_signal")
            if reason:
                x.update(exit_source=source,exit_delay=round(now-x["trigger"],3),
                         exit_drift=round(x["trigger_net"]-net,2),exit_books=books)
            else:
                trigger=("session close" if now>=end-900 else "protective stop" if net<=-x["stop"]
                         else "profit target" if net>=x["target"] else None)
                if trigger:
                    x.update(trigger=now,exit_signal=trigger,trigger_net=net)
            db.execute("""UPDATE trials SET terms=?,marked=?,net=?,closed=?,reason=?
                WHERE rowid=? AND reason IS NULL""",(encode(x),now,net,now if reason else None,reason,key))


def expire(db,day,now,session):
    with db:
        db.execute("""UPDATE trials SET reason='unresolved' WHERE reason IS NULL
            AND (day<? OR (day=? AND ?))""",(day,day,session is None))
        db.execute("""UPDATE signals SET state='expired signal' WHERE state='pending'
            AND (day<? OR decided<? OR ?)""",(day,now-15,session is None))


def watch(root,now,fetch=fetch_books,clock=time.time):
    session=session_at(now)
    day=str(exchange_date(datetime.fromtimestamp(now,timezone.utc)))
    with closing(ledger(root)) as db:
        expire(db,day,now,session)
        if (root/STUDY).is_file():
            try:
                with closing(ledger(root,STUDY)) as study:
                    expire(study,day,now,session)
            except (OSError,sqlite3.Error):
                LOG.warning("Managed expiry unavailable")
        if not session:
            return
        names=names_for(db,day,root)
        if not names or len(names)>32:
            return
        with db:
            if not db.execute("""INSERT INTO polls VALUES(1,?) ON CONFLICT(id)
                DO UPDATE SET last=excluded.last WHERE last<=excluded.last-15""",(now,)).rowcount:
                return
    raw=fetch(names)
    event(root,raw,clock(),"poll")


def opening_delay(now):
    """Bound an idle minute to the next regular open without polling overnight."""
    at = datetime.fromtimestamp(now, timezone.utc)
    session = get_market_session(MarketCalendar.NYSE, exchange_date(at))
    if session and at < session.market_open:
        return min(60, session.market_open.timestamp() - now)
    return 60


async def worker(root,symbol):
    while True:
        delay=3
        try:
            now=time.time()
            session=session_at(now)
            if symbol is None:
                if session or (root/FILE).exists():
                    await asyncio.to_thread(watch,root,now)
                delay=2 if session else max(0,now+opening_delay(now)-time.time())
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


def report(root,requested=None,*,exact=False):
    available=(root/"enabled").is_file() and not (root/"pause-auto-paper").exists()
    result=dict(enabled=available,days=[],day=None,rows=[],trades=[],scans=[],net=0,
                qwen=bool(os.getenv("DASHBOARD_QWEN_HOST")) and not (root/"pause-ai").exists())
    if not (root/FILE).exists():
        return result
    with closing(read(root/FILE)) as db:
        days=([requested] if db.execute("SELECT 1 FROM scans WHERE day=? LIMIT 1",(requested,)).fetchone()
              else []) if exact else [r[0] for r in db.execute("SELECT DISTINCT day FROM scans ORDER BY day DESC LIMIT 90")]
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
            if symbol=="NDX" and decisions and scans[0][1]:
                result["index_filters"]=decisions[0].get("_index")
            for style in STYLES:
                trades=db.execute("""SELECT entered,terms,marked,net,closed,reason FROM trials
                    WHERE symbol=? AND style=? AND day=? ORDER BY entered DESC""",(symbol,style,day)).fetchall()
                signals=db.execute("""SELECT state FROM signals WHERE symbol=? AND style=?
                    AND day=? ORDER BY slot DESC""",(symbol,style,day)).fetchall()
                closed=[r[3] for r in trades if r[4] is not None]
                wins=sum(x>0 for x in closed)
                result["net"]+=sum(closed)
                result["rows"].append(dict(symbol=symbol,strategy=style,
                    pending=signals.count(("pending",)),
                    blocked=sum(s.startswith("limit: ") for s, in signals),
                    last_block=next((s for s, in signals if s.startswith("limit: ")),None),
                    missed=sum(s in ("expired signal","failed recheck") for s, in signals),
                    eligible=sum(style in d for d in decisions),entries=len(trades),
                    wins=wins,losses=sum(x<0 for x in closed),flat=closed.count(0),
                    rate=wins/len(closed) if closed else None,net=round(sum(closed),2),
                    active=sum(r[5] is None for r in trades),unresolved=sum(r[5]=="unresolved" for r in trades),
                    last=next((signals[0][0] if d[style]=="pending" and signals else d[style] for d in decisions if style in d),"observation only"
                               if style=="short_call" else "no match")))
                for entered,raw,marked,net,exit_at,reason in trades:
                    x=json.loads(raw)
                    result["trades"].append(dict(symbol=symbol,strategy=style,entered=entered,
                        legs=x["legs"],cash=x["cash"],fees=x["cost"],pop=x["pop"],ev=x["ev"],
                        stop=x["stop"],target=x["target"],marked=marked,net=net,closed=exit_at,
                        execution={k:x.get(k) for k in ("entry_source","entry_delay","entry_drift",
                            "exit_source","exit_delay","exit_drift")},
                        reason=reason or (x["exit_signal"]+" pending" if "exit_signal" in x else "open")))
        result["trades"].sort(key=lambda x:-x["entered"])
        result["net"]=round(result["net"],2)
        return result


def open_holdings(root, now):
    """Read active simulation marks separately from manual and brokerage positions."""
    from app.services.managed_study import ARMS
    day=str(exchange_date(datetime.fromtimestamp(now,timezone.utc)))
    rows=[]
    closed=[]
    for filename in (FILE,STUDY):
        if not (root/filename).is_file():
            continue
        with closing(read(root/filename)) as db:
            for symbol,style,entered,raw,marked,net,exit_at,reason in db.execute(
                    """SELECT symbol,style,entered,terms,marked,net,closed,reason FROM trials
                       WHERE day=? AND ((reason IS NULL AND closed IS NULL)
                       OR (closed IS NOT NULL AND reason IS NOT NULL AND reason!='unresolved'))
                       ORDER BY symbol,style""",(day,)):
                if symbol not in (ARMS if filename==STUDY else ROOTS):
                    continue
                x=json.loads(raw)
                bucket=rows if exit_at is None else closed
                bucket.append(dict(portfolio=symbol if filename==STUDY else "operational",
                    closed=exit_at,reason=reason,
                    symbol="QQQ" if filename==STUDY else symbol,strategy=style,
                    legs=x["legs"],entered=entered,cash=x["cash"],fees=x["cost"],
                    risk=x["risk"],target=x["target"],stop=x["stop"],marked=marked,
                    net=net if marked or exit_at else None,trigger=x.get("exit_signal")))
    return dict(day=day,positions=rows,closed=sorted(closed,key=lambda x:-x["closed"]),at=now)


def filled_sessions(root, day=None, offset=0):
    """Actual simulation entries only. Shadow replays and pending signals aren't fills."""
    from app.services.managed_study import ARMS
    days, rows = set(), []
    for filename, sources in ((FILE, tuple(ROOTS)), (STUDY, ARMS)):
        if not (root/filename).is_file():
            continue
        with closing(read(root/filename)) as db:
            allowed = ",".join("?" for _ in sources)
            where = f" FROM trials WHERE entered IS NOT NULL AND symbol IN ({allowed})"
            days.update(d for d, in db.execute("SELECT DISTINCT day"+where, sources))
            query = "SELECT day,symbol,style,entered,terms,closed,reason,net"+where
            args = list(sources)
            if day:
                query += " AND day=?"
                args.append(str(day))
            query += " ORDER BY entered DESC, rowid DESC LIMIT ?"
            for date,symbol,style,entered,raw,closed,reason,net in db.execute(query, (*args,offset+51)):
                resolved = closed is not None and reason not in (None,"unresolved")
                status = "closed" if resolved else "unresolved" if reason or closed else "open"
                rows.append((entered, date, symbol if filename==STUDY else "operational",
                             "QQQ" if filename==STUDY else symbol, style, raw, status,
                             closed if resolved else None, net if resolved else None, reason if resolved else None))
    rows.sort(key=lambda row: -row[0])
    page = []
    for entered,date,portfolio,symbol,style,raw,status,closed,net,reason in rows[offset:offset+50]:
        terms = json.loads(raw)
        page.append(dict(day=date,portfolio=portfolio,symbol=symbol,strategy=style,
                         legs=terms["legs"],cash=terms["cash"],entered=entered,
                         status=status,closed=closed,net=net,reason=reason))
    return dict(days=sorted(days,reverse=True),rows=page,more=len(rows)>offset+50)
