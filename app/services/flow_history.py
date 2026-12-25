"""Opt-in QQQ SIP event reconstruction. Only aggregate metrics persist."""
from contextlib import closing
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import sqlite3
import stat
import time

import httpx

from app.analytics import qqq_flow
from app.services import qqq_history as history
from app.services.exit_study import read

FILE = "qqq-flow-v1.sqlite"
KEYS = Path.home()/".config/pxmxt-paper/alpaca-data.json"


def headers(path):
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_size>4096:
            raise ValueError("Private key file required")
        pair = json.load(f)
    if not all(isinstance(pair[k],str) and pair[k].strip() for k in ("key","secret")):
        raise ValueError("Invalid credentials")
    return {"APCA-API-KEY-ID":pair["key"],"APCA-API-SECRET-KEY":pair["secret"]}


def pages(client,kind,start,end):
    if kind not in ("trades","quotes"):
        raise ValueError("Invalid event type")
    params = dict(start=start.isoformat(),end=end.isoformat(),limit=10000,feed="sip",sort="asc")
    seen = set()
    for _ in range(60):
        r = client.get("https://data.alpaca.markets/v2/stocks/QQQ/"+kind,params=params)
        r.raise_for_status()
        page = r.json()
        if page["symbol"]!="QQQ" or not isinstance(page[kind],list) or len(page[kind])>10000:
            raise ValueError("Invalid feed")
        yield from page[kind]
        token = page.get("next_page_token")
        if token is None:
            return
        if not token or token in seen:
            raise ValueError("Pagination loop")
        seen.add(token)
        params["page_token"] = token
        time.sleep(.4)
    raise ValueError("Incomplete window")


def events(client,kind,start,end):
    return list(pages(client,kind,start,end))


def fetch(start,end):
    if end>datetime.now(timezone.utc)-timedelta(minutes=16):
        raise ValueError("Historical SIP only")
    with httpx.Client(headers=headers(KEYS),timeout=12,trust_env=False,follow_redirects=False) as client:
        quotes = pages(client,"quotes",start,end)
        def delayed():
            time.sleep(.4)
            yield from pages(client,"trades",start,end)
        trades = delayed()
        return qqq_flow.historical(trades,quotes,int(start.timestamp())*10**9,int(end.timestamp())*10**9)


def ledger(root):
    path = root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    db = sqlite3.connect(path,timeout=2)
    db.executescript("""
      CREATE TABLE IF NOT EXISTS windows(stamp INTEGER PRIMARY KEY, day TEXT, tries INTEGER,
          state TEXT, body TEXT, review TEXT);
      CREATE TABLE IF NOT EXISTS stream(stamp INTEGER PRIMARY KEY, body TEXT);
    """)
    return db


def step(root,now,lookup=fetch):
    if not KEYS.is_file():
        return 300
    end = history.target(now)
    if not end:
        return 300
    with closing(ledger(root)) as db:
        done = dict(db.execute("""SELECT stamp,CASE WHEN state='invalid or incomplete' THEN 0
                                ELSE tries END FROM windows WHERE body IS NULL"""))
        complete = {r[0] for r in db.execute("SELECT stamp FROM windows WHERE body IS NOT NULL")}
        for day,session in sorted(history.days(end).items(),reverse=True):
            for offset in (60,150,270,330):
                stop = session.market_open+timedelta(minutes=offset)
                stamp = int(stop.timestamp())
                if stop>=session.market_close or stamp in complete or done.get(stamp,0)>=3:
                    continue
                tries = done.get(stamp,0)+1
                body, state, delay = None,"invalid or incomplete v2",60
                try:
                    body = history.encode(lookup(stop-timedelta(minutes=5),stop))
                    state,delay = "complete",10
                except httpx.HTTPStatusError as exc:
                    code = exc.response.status_code
                    state,delay = "HTTP "+str(code),900 if code in (401,403,429) else 120
                    if code in (401,403,429):
                        tries -= 1
                except (httpx.HTTPError,ValueError,KeyError,TypeError,ArithmeticError,OSError):
                    pass
                with db:
                    db.execute("INSERT OR REPLACE INTO windows VALUES(?,?,?,?,?,NULL)",
                               (stamp,str(day),tries,state,body))
                return delay
    return 1800


def report(root):
    status = dict(enabled=(root/"flow-enabled").is_file(),configured=KEYS.is_file(),complete=0,pending=0,errors={},latest=None)
    if not (root/FILE).exists():
        return status
    try:
        with closing(read(root/FILE)) as db:
            status["errors"] = dict(db.execute("SELECT state,count(*) FROM windows WHERE body IS NULL GROUP BY state"))
            status["complete"],pending = db.execute("SELECT count(*),sum(review IS NULL) FROM windows WHERE body IS NOT NULL").fetchone()
            status["pending"] = pending or 0
            row = db.execute("SELECT stamp,body,review FROM windows WHERE body IS NOT NULL ORDER BY stamp DESC LIMIT 1").fetchone()
            if row:
                status["latest"] = dict(at=row[0],metrics=json.loads(row[1]),review=json.loads(row[2]) if row[2] else None)
            status["validation"] = validation(root,db)
            status["paired"] = paired(root,db)
            stream = db.execute("SELECT stamp,body FROM stream ORDER BY stamp DESC LIMIT 1").fetchone()
            if stream:
                status["stream"] = dict(at=stream[0],**json.loads(stream[1]))
    except (OSError,sqlite3.Error,ValueError,KeyError,TypeError,IndexError):
        status["errors"] = {"unavailable":1}
    try:
        from app.services import flow_context,flow_pairs
        status["calibration"]=flow_context.report(root)
        status["comparison"]=flow_pairs.report(root)
    except (OSError,sqlite3.Error,KeyError,TypeError,ValueError,ArithmeticError,IndexError):
        status["comparison_unavailable"]=True
    return status


async def review(root):
    from app.services import ai_research as ai
    from app.services.model_scheduler import scheduler
    if (not (root/FILE).exists() or not os.getenv("DASHBOARD_QWEN_HOST") or
            history.target(datetime.now(timezone.utc)) is None or (root/"pause-ai").exists()
            or scheduler.pending or scheduler.active.total()):
        return 180
    with closing(ledger(root)) as db:
        row = db.execute("SELECT stamp,body FROM windows WHERE body IS NOT NULL AND review IS NULL ORDER BY stamp DESC LIMIT 1").fetchone()
        if not row:
            return 300
        answer = await ai.ask("history_review",
            "Retrospective QQQ equity SIP five-minute window only. Assess reliability of estimated "
            "touch-based trade side. Coverage is classified volume share. VPIN is a proxy. "
            "Hawkes values are log gains per event vs Poisson. Never infer option aggressors or trades.",
            json.loads(row[1]),dict(concern=ai.option(["coverage","liquidity","clustering","uncertain"])))
        with db:
            db.execute("UPDATE windows SET review=? WHERE stamp=? AND review IS NULL",
                       (history.encode(answer),row[0]))
    return 60


def paired(root,db):
    """Retrospective near-anchor credit comparisons. Never historical input to live inference."""
    from app.services import decision_desk, desk_evidence
    path = root/decision_desk.FILE
    if not path.is_file():
        return None
    matched = {}
    with closing(read(path)) as desk:
        for stamp,day,raw in db.execute("""SELECT stamp,day,body FROM windows
                 WHERE body IS NOT NULL ORDER BY stamp DESC LIMIT 800"""):
            metrics = json.loads(raw)
            pressure = metrics["pressure"]
            if pressure is None:
                continue
            row = desk.execute("SELECT body,close FROM studies WHERE slot=? AND day=? AND close>0",
                               (stamp//300,day)).fetchone()
            if not row:
                continue
            body = json.loads(row[0])
            if not 0<=datetime.fromisoformat(body["at"]).timestamp()-stamp<60:
                continue
            candidate = next((r for r in body["rows"] if r["strategy"] in ("bull_put","bear_call")
                              and r["expiry"]==day and not r["failures"]),None)
            if not candidate:
                continue
            net = desk_evidence.settlement(candidate,row[1])-max(0,1.30-candidate["commission"])-2
            adverse = pressure*(1 if candidate["strategy"]=="bear_call" else -1)>.25
            matched[day] = (net,adverse)
    if not matched:
        return None
    kept = [x for x,avoid in matched.values() if not avoid]
    return dict(days=len(matched),skips=len(matched)-len(kept),
                baseline=round(sum(x for x,_ in matched.values()),2),filtered=round(sum(kept),2),
                stressed=round(sum(kept)-2*len(kept),2),promotion=False)


def validation(root,db):
    """Separate directional diagnostic even when no eligible vertical exists."""
    path = root/history.FILE
    if not path.is_file():
        return None
    hits,dates,observations = 0,set(),0
    with closing(read(path)) as src:
        cached = {}
        for stamp,day,raw in db.execute("""SELECT stamp,day,body FROM windows
                WHERE body IS NOT NULL ORDER BY stamp DESC LIMIT 800"""):
            pressure = json.loads(raw)["pressure"]
            if pressure is None or abs(pressure)<=.25:
                continue
            if day not in cached:
                r = src.execute("SELECT bars FROM sessions WHERE symbol='QQQ' AND day=?",(day,)).fetchone()
                cached[day] = {b[0]:b[4] for b in json.loads(r[0])} if r else {}
            bars = cached[day]
            if stamp-300 not in bars or stamp not in bars:
                continue
            observations += 1
            hits += int((bars[stamp]-bars[stamp-300])*pressure>0)
            dates.add(day)
    if observations:
        return dict(days=len(dates),observations=observations,hits=hits)
