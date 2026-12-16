"""Bounded QQQ quote observation. Never reads positions, orders or transaction history."""
import asyncio
from contextlib import closing
from datetime import datetime,timezone
import json
import logging
import os
import shutil
import sqlite3
from statistics import mean

from app.analytics.management import model, YEAR
from app.data.option_identity import parse_option_symbol
from app.market_calendar import MarketCalendar,get_market_session
from app.market_time import exchange_date
from app.services.ai_research import read_sample
from app.services.operations import reader,encode
from app.services.position_watch import quote
from app.services.qqq_research import ROOT,RESERVE

FILE = "execution-watch-v1.sqlite"
INTERVAL = 15


def ledger(root):
    path = root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    db = sqlite3.connect(path,timeout=2)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS batches(at REAL PRIMARY KEY,body TEXT);
        CREATE TABLE IF NOT EXISTS cohorts(slot INTEGER PRIMARY KEY,day TEXT,body TEXT);
    """)
    return db


def select(sample,session):
    chain = sample["chain"]
    if chain["underlying_symbol"]!="QQQ":
        return []
    quotes = {q["contract"]["contract_symbol"]:q for q in chain["contracts"]}
    selected,names = [],set()
    # Take one eligible candidate per strategy before additional examples.
    by_style = {}
    for row in sample["forecasts"][:25]:
        by_style.setdefault(row["strategy"],[]).append(row)
    for i in range(6):
        for group in by_style.values():
            if len(group)<=i:
                continue
            row = group[i]
            ids = [l["id"] for l in row["legs"]]
            if not ids or len(ids)>2 or len(names.union(ids))>6:
                continue
            legs = []
            for leg in row["legs"]:
                name = leg["id"]
                try:
                    identity = parse_option_symbol(name)
                except ValueError:
                    break
                q = quotes.get(name)
                if (not q or identity.root!="QQQ" or identity.expiration!=session.session_date
                        or q["contract"]["multiplier"]!=100 or not q["implied_volatility"]
                        or float(identity.strike)!=q["contract"]["strike"]):
                    break
                legs.append(dict(symbol=name,kind=identity.option_type,side=leg["side"],
                    bid=q["bid_size"],ask=q["ask_size"],strike=float(identity.strike),
                    bid_price=q["bid"],ask_price=q["ask"],iv=q["implied_volatility"]))
            if len(legs)!=len(ids):
                continue
            at = datetime.fromisoformat(sample["at"])
            seconds = (session.market_close-at).total_seconds()
            policy = sample["policy"]
            m = model(chain["underlying_price"],legs,seconds/YEAR,seconds-300,row["commission"],
                      1,policy["risk_free_rate"],policy["dividend_yield"])
            if not m or not m["selected"]:
                continue
            names.update(ids)
            selected.append(dict(legs=[[l["symbol"],l["side"]] for l in legs],strategy=row["strategy"],
                start=at.timestamp(),end=at.timestamp()+m["seconds"],fee=row["commission"],
                cost=sum(100*l["entry"]*l["side"] for l in row["legs"]),target=m["target"],
                stop=-m["risk"]*.5,estimate=m["selected"]["capture"]))
        if len(names)>=6:
            break
    return selected


def fetch_quotes(names):
    from app.data.providers.schwab_auth import get_schwab_client
    from app.data.providers.schwab_concurrency import schwab_request_lock
    from app.services.ticket_broker import fetch
    client = get_schwab_client()
    with schwab_request_lock():
        now = datetime.now(timezone.utc)
        session = get_market_session(MarketCalendar.NYSE,exchange_date(now))
        if (not 1<=len(names)<=6 or not session or not session.market_open<=now<session.market_close
                or any(parse_option_symbol(n).root!="QQQ" or
                       parse_option_symbol(n).expiration!=session.session_date for n in names)):
            return {}
        return fetch(client,client.get_quotes,names)


def tick(root,now,read=fetch_quotes,clock=lambda:datetime.now(timezone.utc)):
    if not (root/"enabled").is_file() or not (root/"samples.sqlite").is_file() or shutil.disk_usage(root).free<RESERVE:
        return
    if not (root/FILE).exists():
        with closing(ledger(root)):
            pass
    session = get_market_session(MarketCalendar.NYSE,exchange_date(now))
    if not session or not session.market_open<=now<session.market_close:
        return
    ts = now.timestamp()
    with closing(ledger(root)) as db:
        latest = db.execute("SELECT slot,body FROM cohorts ORDER BY slot DESC LIMIT 1").fetchone()
        cases = json.loads(latest[1]) if latest else []
        if not cases or ts>cases[0]["end"]+15:
            slot = int(ts)//300
            if latest and latest[0]>=slot:
                return
            with closing(reader(root/"samples.sqlite")) as src:
                sample = read_sample(src,slot)
            if not sample or not 0<=(now-datetime.fromisoformat(sample["at"])).total_seconds()<=45:
                return
            cases = select(sample,session)
            with db:
                db.execute("INSERT INTO cohorts VALUES(?,?,?)",(slot,str(session.session_date),encode(cases)))
        if not cases:
            return
        names = sorted({n for r in cases for n,_ in r["legs"]})
        with db:
            # Claim before I/O, including failed attempts and restarts.
            if not db.execute("""INSERT INTO batches SELECT ?,NULL WHERE NOT EXISTS
                    (SELECT 1 FROM batches WHERE at>?)""",(ts,ts-INTERVAL)).rowcount:
                return
        raw = read(names)
        received = clock()
        if not now<=received<session.market_close:
            return
        observations = {}
        for name in names:
            q = quote(raw,name,received)
            if (q and q["fresh"] and q["at"]>=session.market_open.timestamp() and q["bid"]>0
                    and 0<=received.timestamp()-q["at"]<=15 and (q["bid_size"] or 0)>0
                    and (q["ask_size"] or 0)>0):
                observations[name] = [q["bid"],q["ask"],q["at"]]
        with db:
            db.execute("UPDATE batches SET body=? WHERE at=?",
                       (encode([received.timestamp(),observations]),ts))


def replay(case,batches):
    """Conservative quote replay. Missing, repeated or unsynchronized legs interrupt coverage."""
    points = []
    seen = {}
    for ts,quotes in batches:
        if not case["start"]<=ts<=case["end"]+20:
            continue
        if any(n not in quotes or quotes[n][2]<=seen.get(n,case["start"]) for n,_ in case["legs"]):
            continue
        times = [quotes[n][2] for n,_ in case["legs"]]
        if max(times)-min(times)>10:
            continue
        seen = {n:quotes[n][2] for n,_ in case["legs"]}
        close = sum(side*100*quotes[n][0 if side>0 else 1] for n,side in case["legs"])
        points.append((ts,close-case["cost"]-2*case["fee"]))
    if not points or points[0][0]-case["start"]>35:
        return None
    for i,(ts,pnl) in enumerate(points):
        if i and ts-points[i-1][0]>25:
            return None
        if ts>case["end"]:
            return 0
        if pnl<=case["stop"]:
            return 0
        if pnl>=case["target"]:
            due = min(ts+120,case["end"])
            if due<ts+120:
                return 0
            for j in range(i+1,len(points)):
                if points[j][0]-points[j-1][0]>25:
                    return None
                if points[j][0]>=due:
                    return int(points[j][1]>=case["target"])
            return None
    return 0 if points[-1][0]>=case["end"] else None


def report(root,now):
    if not (root/FILE).is_file():
        return None
    with closing(reader(root/FILE)) as db:
        latest = db.execute("SELECT max(at) FROM batches WHERE body IS NOT NULL AND body NOT LIKE '%{}]'").fetchone()[0]
        days = {}
        total = 0
        for day,raw in db.execute("SELECT day,body FROM cohorts ORDER BY slot DESC LIMIT 390"):
            cases = json.loads(raw)
            if not cases or cases[0]["end"]+25>=now:
                continue
            rows = [json.loads(r[0]) for r in db.execute("""SELECT body FROM batches
                WHERE at BETWEEN ? AND ? AND body IS NOT NULL ORDER BY at""",
                (cases[0]["start"],cases[0]["end"]+20))]
            for c in cases:
                total += 1
                actual = replay(c,rows)
                if actual is not None:
                    days.setdefault(day,[]).append((actual,c["estimate"]))
        matched = sum(map(len,days.values()))
        def average(fn):
            return mean(mean(fn(y,p) for y,p in rows) for rows in days.values()) if days else None
        return dict(latest=latest,days=len(days),total=total,matched=matched,observed=average(lambda y,p:y),
                    predicted=average(lambda y,p:p),brier=average(lambda y,p:(y-p)**2))


async def run(root=ROOT):
    while True:
        try:
            await asyncio.to_thread(tick,root,datetime.now(timezone.utc))
        except Exception as exc:
            logging.getLogger(__name__).warning("Quote sampling unavailable (%s)",type(exc).__name__)
        await asyncio.sleep(INTERVAL)
