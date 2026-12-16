"""Durable retrospective reviews. No live signals, performance labels or broker access."""
from contextlib import closing, contextmanager
from datetime import datetime
import gzip
import json
import math
import os
import re
import sqlite3
import zlib

from sqlalchemy import select

from app.database.models import ResearchSnapshot
from app.services import ai_research as ai, ticket_broker
from app.services.model_scheduler import model_for


def owner():
    try:
        value = (ticket_broker.HOME/"ticket-owner").read_text().strip()
        return value if re.fullmatch("[0-9a-f]{64}",value) else None
    except OSError:
        return None


def connect(root):
    path = root/"backfill.sqlite"
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    db = sqlite3.connect(path,timeout=2)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS progress(source TEXT PRIMARY KEY, last INTEGER);
        CREATE TABLE IF NOT EXISTS invalid(scope TEXT, key TEXT, PRIMARY KEY(scope,key));
        CREATE TABLE IF NOT EXISTS jobs(
            scope TEXT, key TEXT, observed REAL, details TEXT, due REAL DEFAULT 0,
            attempts INTEGER DEFAULT 0, completed REAL, result TEXT,
            PRIMARY KEY(scope,key));
        CREATE INDEX IF NOT EXISTS pending ON jobs(completed,observed);
    """)
    return db


def cursor(db,source):
    row = db.execute("SELECT last FROM progress WHERE source=?",(source,)).fetchone()
    return row[0] if row else 0


def advance(db,source,last):
    db.execute("INSERT OR REPLACE INTO progress VALUES(?,?)",(source,last))


def enqueue(db,scope,key,at,job):
    db.execute("INSERT OR IGNORE INTO jobs(scope,key,observed,details) VALUES(?,?,?,?)",
               (scope,key,at,json.dumps(job,allow_nan=False)))


@contextmanager
def checked(db,scope,key):
    # A malformed historical record must not block every later sample.
    try:
        yield
    except (AttributeError,KeyError,IndexError,TypeError,ValueError,ArithmeticError,EOFError,gzip.BadGzipFile,zlib.error):
        db.execute("INSERT OR IGNORE INTO invalid VALUES(?,?)",(scope,key))


def index_qqq(root,db,now):
    path = root/"samples.sqlite"
    if not path.exists():
        return
    # Only completed five-minute windows. Current decisions always go first.
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=1)) as source, \
            closing(ai.ledger(root)) as reports:
        slots = source.execute("""SELECT slot FROM samples WHERE slot>? AND slot<?
            AND payload IS NOT NULL ORDER BY slot LIMIT 40""",
            (cursor(db,"qqq"),int(now)//ai.PERIOD)).fetchall()
        for (slot,) in slots:
            for kind in ("review","regime"):
                key = f"{kind}-{slot}"
                if kind=="regime" and slot%3:
                    continue
                if reports.execute("SELECT 1 FROM reports WHERE id=?",(key,)).fetchone():
                    continue
                with checked(db,"qqq",key):
                    data = ai.read_sample(source,slot)
                    at = datetime.fromisoformat(data["at"]).timestamp()
                    if int(at)//ai.PERIOD!=slot:
                        raise ValueError("Mismatched archive timestamp")
                    if kind=="review" and not data["forecasts"]:
                        continue
                    trend = []
                    if kind=="regime":
                        for idx in range(slot-3,slot+1):
                            prior = ai.read_sample(source,idx)
                            if prior:
                                trend.append(prior["chain"]["underlying_price"])
                    enqueue(db,"qqq",key,at,dict(kind=kind,symbol="QQQ",at=at,trend=trend,
                            rows=ai.features(data) if kind=="review" else [],days=30,retrospective=True))
            advance(db,"qqq",slot)


def index_discovery(db,who,session,now):
    # Only owner-approved Discovery samples. Never read account or order history.
    query = select(ResearchSnapshot).where(ResearchSnapshot.owner==who,
        ResearchSnapshot.kind=="discovery_sample",ResearchSnapshot.id>cursor(db,who)
        ).order_by(ResearchSnapshot.id).limit(100)
    for sample in session.scalars(query):
        at = sample.observed_at.timestamp()
        if at>now:
            break
        with checked(db,who,str(sample.id)):
            data = sample.payload
            if data["rows"] and not data.get("pick") and data.get("review_source")!="qwen":
                rows = [{k:r[k] for k in ("rank","strategy","net_pop","maximum_loss","expected_net_pnl")}
                        for r in data["rows"][:25]]
                if [r["rank"] for r in rows]!=list(range(1,len(rows)+1)):
                    raise ValueError("Invalid rank sequence")
                enqueue(db,who,str(sample.id),at,dict(kind="discovery",symbol=sample.series,
                        stale=data["stale"],legacy="review_source" not in data,at=at,rows=rows))
        advance(db,who,sample.id)


REPLAYS = ("decision_desk","closing_forecast")


def index_replays(root,db,now):
    """Read only archived model inputs, never live reviews or realized outcomes."""
    from app.services import decision_desk, strike_desk
    sources = (
        ("decision_desk",decision_desk.FILE,"studies","review",decision_desk.committee_inputs),
        ("closing_forecast",strike_desk.FILE,"predictions","comment",strike_desk.comment_inputs),
    )
    for kind,file,table,column,extract in sources:
        path = root/file
        if not path.is_file():
            continue
        # Leave a full extra slot for live inference and its commit. The
        # original workers only write within their short observation windows.
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=1)) as source:
            records = source.execute(f"""SELECT slot,CASE WHEN {column} IS NULL THEN body END
                FROM {table} WHERE slot>? AND slot<? ORDER BY slot LIMIT 40""",
                (cursor(db,kind),int(now)//ai.PERIOD-1)).fetchall()
        with db:
            for slot,raw in records:
                key = f"{kind}-{slot}"
                if raw is not None:
                    with checked(db,"qqq",key):
                        body = json.loads(raw)
                        if kind=="decision_desk":
                            observed = datetime.fromisoformat(body["at"])
                            if observed.utcoffset() is None:
                                raise ValueError("Missing time zone")
                            at = observed.timestamp()
                            deadline = body["until"]
                        else:
                            at = body["at"]
                            deadline = min(body["end"],at+ai.PERIOD)
                        if not (math.isfinite(at) and int(at)//ai.PERIOD==slot
                                and math.isfinite(deadline) and deadline<now):
                            raise ValueError("Invalid archived observation")
                        if kind!="decision_desk" or body["rows"]:
                            evidence = extract(body)
                            if len(json.dumps(evidence.get("inputs",evidence),allow_nan=False,
                                              separators=(",",":")))>14000:
                                raise ValueError("Oversized archive")
                            enqueue(db,"qqq",key,at,dict(kind=kind,at=at,symbol="QQQ",evidence=evidence))
                advance(db,kind,slot)


def index(root,now):
    from app.database.connection import SessionLocal
    who = owner()
    with closing(connect(root)) as db:
        with db:
            index_qqq(root,db,now)
        if who:
            with db, SessionLocal() as session:
                index_discovery(db,who,session,now)
        index_replays(root,db,now)


def next_job(root,now):
    with closing(connect(root)) as db:
        row = db.execute("""SELECT scope,key,details FROM jobs WHERE scope IN ('qqq',?)
            AND completed IS NULL AND due<=? ORDER BY observed,key LIMIT 1""",(owner(),now)).fetchone()
    if not row:
        return None
    scope,key,details = row
    job = json.loads(details)
    if scope=="qqq" and job["kind"] not in REPLAYS:
        with closing(ai.ledger(root)) as reports:
            job["memory"] = ai.summarize(reports,job["at"])
    return scope,key,job


async def evaluate(job):
    if job["kind"] in REPLAYS:
        from app.services import decision_desk, strike_desk
        module = decision_desk if job["kind"]=="decision_desk" else strike_desk
        review = await module.review_inputs(job["evidence"],retrospective=True)
        return dict(model=model_for("backfill"),retrospective=True,review=review)
    if job["kind"]!="discovery":
        return await ai.process(job)
    rows = job["rows"]
    choice = await ai.ask("backfill",
        "Retrospective review of archived Discovery rows only. No fresh quotes, depth, news or outcomes. "
        "Review each row in rank order. Choose its strongest feature and greatest concern. "
        "Choose a preferred rank or 0 to abstain. Never suggest a trade.",
        dict(rows=rows,stale=job["stale"]),
        dict(rank=ai.option(list(range(len(rows)+1))),focus=ai.option(ai.STRENGTH),
             strength=ai.schema_list(ai.STRENGTH,len(rows)),
             concern=ai.schema_list(["payoff","loss","uncertain"],len(rows))))
    return dict(pick=choice["rank"],focus=choice["focus"],model=model_for("backfill"),
                rows=[dict(r,strength=s,concern=c) for r,s,c in
                      zip(rows,choice["strength"],choice["concern"],strict=True)])


def finish(root,scope,key,result,now):
    with closing(connect(root)) as db, db:
        if result is None:
            db.execute("""UPDATE jobs SET due=?,attempts=attempts+1
                       WHERE scope=? AND key=? AND completed IS NULL""",(now+60,scope,key))
        else:
            db.execute("""UPDATE jobs SET completed=?,result=?
                       WHERE scope=? AND key=? AND completed IS NULL""",
                       (now,json.dumps(result,allow_nan=False),scope,key))


def status(root):
    if not (root/"backfill.sqlite").exists():
        return dict(pending=0,completed=0,retrying=0,recent=[])
    who = owner()
    with closing(connect(root)) as db:
        total,done,retry = db.execute("""SELECT count(*),count(completed),
            count(CASE WHEN completed IS NULL AND attempts>0 THEN 1 END)
            FROM jobs WHERE scope IN ('qqq',?)""",(who,)).fetchone()
        skipped = db.execute("SELECT count(*) FROM invalid WHERE scope IN ('qqq',?)",(who,)).fetchone()[0]
        recovery = {}
        for kind in REPLAYS:
            count,done_count = db.execute("""SELECT count(*),count(completed) FROM jobs
                WHERE scope='qqq' AND key GLOB ?""",(kind+"-*",)).fetchone()
            recovery[kind] = dict(completed=done_count,pending=count-done_count)
        recent = []
        for at,completed,details,result in db.execute("""SELECT observed,completed,details,result
                FROM jobs WHERE scope IN ('qqq',?) AND completed IS NOT NULL
                ORDER BY completed DESC LIMIT 20""",(who,)):
            job,report = json.loads(details),json.loads(result)
            recent.append(dict(at=at,completed=completed,kind=job["kind"],symbol=job["symbol"],
                replay=report.get("review"),stale=job.get("stale",False),legacy=job.get("legacy",False),model=report["model"],
                rows=report.get("rows",[]),pick=report.get("pick"),regime=report.get("regime"),
                focus=report.get("focus",report.get("theme"))))
    return dict(recovery=recovery,skipped=skipped,pending=total-done,completed=done,retrying=retry,recent=recent)
