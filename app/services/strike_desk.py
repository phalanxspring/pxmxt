"""Independent prospective QQQ forecasts. No trading API or account input."""
import asyncio
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from math import isfinite, log, sqrt
import os
import shutil
import sqlite3
from statistics import mean

from app.analytics import strike_forecast as model
from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import exchange_date
from app.services import ai_research as ai
from app.services.operations import reader, encode
from app.services.qqq_research import PERIOD, RESERVE, ROOT

FILE = "strike-v1.sqlite"


def ledger(root):
    path = root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    db = sqlite3.connect(path,timeout=2)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS captures(slot INTEGER PRIMARY KEY,day TEXT,body TEXT);
        CREATE TABLE IF NOT EXISTS predictions(slot INTEGER PRIMARY KEY,day TEXT,created REAL,
            body TEXT,comment TEXT,reviewed REAL);
        CREATE INDEX IF NOT EXISTS by_day ON predictions(day,slot);
        CREATE TABLE IF NOT EXISTS closes(day TEXT PRIMARY KEY,price REAL,received REAL);
        CREATE TABLE IF NOT EXISTS checks(day TEXT PRIMARY KEY,attempt REAL,attempts INTEGER);
    """)
    return db


def bars(start,end):
    from app.data.providers.schwab import SchwabMarketDataProvider
    from app.data.providers.schwab_auth import get_schwab_client
    return SchwabMarketDataProvider(get_schwab_client()).get_historical_prices(
        "QQQ",start_date=start,end_date=end)


def settle(db, now, lookup=bars):
    today = exchange_date(now)
    start = today-timedelta(days=35)
    pending = db.execute("""SELECT DISTINCT day FROM predictions WHERE day>=?
        AND day NOT IN (SELECT day FROM closes) ORDER BY day""",(start.isoformat(),)).fetchall()
    due = []
    for (key,) in pending:
        day = datetime.fromisoformat(key).date()
        session = get_market_session(MarketCalendar.NYSE,day)
        if session and now >= session.market_close+timedelta(minutes=20):
            due.append(day)
    if not due:
        return
    # One bounded lookup per day plus a delayed retry if the provider has no final bar.
    with db:
        if not db.execute("""INSERT INTO checks VALUES(?,?,1) ON CONFLICT(day) DO UPDATE SET
            attempt=excluded.attempt, attempts=attempts+1 WHERE checks.attempt<? AND attempts<2""",
            (today.isoformat(),now.timestamp(),now.timestamp()-3600)).rowcount:
            return
    result = lookup(min(due),max(due))
    with db:
        for bar in result:
            day = exchange_date(bar.timestamp)
            if (day in due and bar.volume>0 and isfinite(bar.close)
                    and 0 < bar.low <= bar.close <= bar.high):
                db.execute("INSERT OR IGNORE INTO closes VALUES(?,?,?)",
                           (day.isoformat(),bar.close,now.timestamp()))


def peers(root,slot,now):
    if not (root/"operations.sqlite").exists():
        return None
    try:
        with closing(reader(root/"operations.sqlite")) as db:
            pair = [json.loads(r[0]) for r in db.execute(
                "SELECT body FROM frames WHERE slot IN (?,?) ORDER BY slot",(slot-1,slot))]
        if len(pair)!=2:
            return None
        a,b = pair
        changes = [log(b[s][0]/a[s][0]) for s in ("SPY","IWM","SMH","TLT")
                   if s in a and s in b and 0<=now-b[s][1]<=180
                   and 240<=b[s][1]-a[s][1]<=360]
        return mean(changes) if len(changes)>=2 else None
    except (ValueError,sqlite3.Error,IndexError,TypeError,ZeroDivisionError):
        return None


def training_set(db, day, now):
    rows = db.execute("""SELECT p.day, p.body, c.price FROM predictions p JOIN closes c USING(day)
        WHERE p.day<? AND c.received<? ORDER BY p.slot DESC LIMIT 4680""",(day,now))
    for d,body,close in rows:
        p = json.loads(body)
        change = log(close/p["spot"])
        losses = None
        if p["implied"] and p["realized"]:
            losses = [mean((model.NORMAL.cdf(log(r["strike"]/p["spot"])/s)
                            - int(close<r["strike"]))**2 for r in p["grid"])
                      for s in (p["implied"],p["realized"])]
        yield d,p["vector"],change/p["sigma"],losses


def headlines(root,now):
    path = root/"ai-research.sqlite"
    if not path.is_file():
        return []
    try:
        with closing(reader(path)) as db:
            row = db.execute("""SELECT body FROM reports WHERE kind='review'
                AND created BETWEEN ? AND ? ORDER BY created DESC LIMIT 1""",
                (now-3600,now)).fetchone()
        return [x["title"][:140] for x in json.loads(row[0]).get("headlines",[])[:3]] if row else []
    except (ValueError,KeyError,TypeError,sqlite3.Error):
        return []


def capture(db, root, now):
    session = get_market_session(MarketCalendar.NYSE,exchange_date(now))
    if not session or not session.market_open<=now<session.market_close:
        settle(db,now)
        return
    slot = int(now.timestamp())//PERIOD
    if now.timestamp()%PERIOD<45 or db.execute("SELECT 1 FROM captures WHERE slot=?",(slot,)).fetchone():
        return
    with closing(reader(root/"samples.sqlite")) as source:
        sample = ai.read_sample(source,slot)
    if not sample or "spot_time" not in sample:
        return
    f = model.features(sample,session)
    if not 0<=now.timestamp()-f["at"]<=120 or now.timestamp()-f["observed"]>180:
        return
    f["peers"] = peers(root,slot,now.timestamp())
    f["headlines"] = headlines(root,now.timestamp())
    previous = db.execute("SELECT body FROM captures WHERE day=? ORDER BY slot",(f["day"],))
    rows = [json.loads(r[0]) for r in previous]+[f]
    forecast = model.predict(rows,list(training_set(db,f["day"],now.timestamp())),slot)
    with db:
        db.execute("INSERT INTO captures VALUES(?,?,?)",(slot,f["day"],encode(f)))
        if forecast:
            body = dict(**f,**forecast)
            db.execute("INSERT INTO predictions VALUES(?,?,?,?,NULL,NULL)",
                       (slot,f["day"],now.timestamp(),encode(body)))
            return slot,body


def comment_inputs(f):
    choices = ["uncertain","volatility","regime"]
    for key in ("pressure","vwap","gamma","peers","momentum"):
        if f.get(key) is not None:
            choices.append(key)
    inputs = {k:f[k] for k in ("spot","remaining","median","bands","pressure","vwap",
                                "gamma","peers","momentum","regime","implied","realized")}
    inputs["headlines"] = f.get("headlines",[])
    if inputs["headlines"]:
        choices.append("news")
    inputs["nearest"] = sorted(f["grid"],key=lambda r:abs(f["spot"]-r["strike"]))[:5]
    return dict(inputs=inputs,choices=choices)


async def comment(f):
    return await review_inputs(comment_inputs(f))


async def review_inputs(evidence, *, retrospective=False):
    inputs,choices = evidence["inputs"],evidence["choices"]
    prefix = "Retrospective replay. Use only archived inputs before the close. " if retrospective else ""
    return await ai.ask("backfill" if retrospective else "strike_review",prefix+
        "Review QQQ through this regular close. Choose directional context, supporting evidence "
        "and a counterweight. Pressure is displayed size, gamma unsigned peak strike, peers mean "
        "log return. Treat disagreement as uncertainty. No trade advice.",
        inputs,dict(bias=ai.option(["bullish","bearish","mixed","uncertain"]),
                    support=ai.option(choices),challenge=ai.option(choices)))


def record_review(root,slot,body,now):
    with closing(ledger(root)) as db, db:
        db.execute("UPDATE predictions SET comment=?,reviewed=? WHERE slot=? AND comment IS NULL",
                   (encode(body),now,slot))


def tick(root,now):
    if not (root/"enabled").is_file() or not (root/"samples.sqlite").exists():
        return
    if shutil.disk_usage(root).free<RESERVE:
        return
    with closing(ledger(root)) as db:
        return capture(db,root,now)


async def run(root=ROOT):
    while True:
        try:
            job = await asyncio.to_thread(tick,root,datetime.now(timezone.utc))
            if job and os.getenv("DASHBOARD_QWEN_HOST") and not (root/"pause-ai").exists():
                slot,f = job
                review = await asyncio.wait_for(comment(f),18)
                now = datetime.now(timezone.utc).timestamp()
                if now<min(f["end"],f["at"]+PERIOD) and not (root/"pause-ai").exists():
                    await asyncio.to_thread(record_review,root,slot,review,now)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("Strike research unavailable (%s)",type(exc).__name__)
        await asyncio.sleep(15)


def evaluate(db):
    records = db.execute("""SELECT p.day,p.body,c.price FROM predictions p
        JOIN closes c USING(day) ORDER BY slot DESC LIMIT 2340""")
    days, scores = set(), []
    bins = [[] for _ in range(5)]
    for day,body,close in records:
        days.add(day)
        score = model.score(json.loads(body),close)
        for p,y in score.pop("bins"):
            bins[min(4,int(5*p))].append((p,y))
        scores.append(score)
    if not scores:
        return None
    metrics = {k:mean(s[k] for s in scores) for k in scores[0]}
    metrics["rmse"] = sqrt(metrics.pop("squared"))
    return dict(**metrics,days=len(days),samples=len(scores),
                calibration=[[len(b),mean(x for x,_ in b),mean(y for _,y in b)]
                             for b in bins if b])


def report(root,now,full=False):
    result = dict(latest=None, current=False, scores=None, history=[])
    if not (root/FILE).is_file():
        return result
    with closing(reader(root/FILE)) as db:
        row = db.execute("""SELECT body,comment,created FROM predictions
                             ORDER BY slot DESC LIMIT 1""").fetchone()
        if not row:
            return result
        body,review,created = row
        f = json.loads(body)
        f["review"] = json.loads(review) if review else None
        f["created"] = created
        f["until"] = min(f["end"],f["observed"]+PERIOD+60)
        result.update(latest=f,current=created<=now.timestamp()<f["until"] and (root/"enabled").exists())
        if full:
            result["scores"] = evaluate(db)
            rows = db.execute("""SELECT body,price FROM predictions LEFT JOIN closes USING(day)
                                 ORDER BY slot DESC LIMIT 78""")
            for raw,price in rows:
                prior = json.loads(raw)
                result["history"].append([prior["at"],prior["spot"],prior["median"],price,
                                          prior["bands"]["80"]])
    return result
