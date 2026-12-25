"""Local after-hours validation and prospective shadow checks for QQQ only."""
from contextlib import closing
from datetime import datetime, timezone
import json
import os
import sqlite3

from app.analytics import qqq_lab as lab
from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import exchange_date
from app.services import qqq_history as history
from app.services.exit_study import read

FILE = "qqq-lab-v1.sqlite"


def replay(records, calendar):
    samples = {name: [] for name in lab.CLOCKS.values()}
    previous = None
    for date, session in sorted(calendar.items()):
        day = str(date)
        if day not in records:
            previous = None
            continue
        raw, close = records[day]
        bars = json.loads(raw)
        start = session.market_open.timestamp()
        full = session.market_close.timestamp()-start == 23400
        if (previous and full and len(bars)==78 and
                all(b[0]==start+i*300 for i,b in enumerate(bars))):
            observations = {clock: lab.observation(day,bars,previous,close,n)
                            for n,clock in lab.CLOCKS.items()}
            for clock, item in observations.items():
                samples[clock].append(item)
        previous = close
    return samples


def step(root, now):
    end = history.target(now)
    if not end or not (root/history.FILE).is_file():
        return 300
    calendar = history.days(end)
    with closing(read(root/history.FILE)) as src:
        rows = src.execute("""SELECT day,bars,close,received FROM sessions
            WHERE symbol='QQQ' AND day BETWEEN ? AND ? ORDER BY day""",
            (str(min(calendar)),str(end))).fetchall()
    if not rows:
        return 600
    day = rows[-1][0]
    from app.services import entry_study
    entry = entry_study.load(root) or {}
    daily = entry.get("daily") if entry.get("end","") <= str(end) else None
    version = history.encode(["boost-v1",daily,str(end),len(rows),max(r[3] for r in rows)])
    path = root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    with closing(sqlite3.connect(path,timeout=2)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS runs(day TEXT PRIMARY KEY,
            version TEXT, metrics TEXT, profiles TEXT, review TEXT)""")
        if db.execute("SELECT 1 FROM runs WHERE day=? AND version=?", (day,version)).fetchone():
            return 900
        samples = replay({d:(raw,c) for d,raw,c,_ in rows}, calendar)
        metrics = {k:v for k,x in samples.items() if (v:=lab.validate(x))}
        if not metrics:
            return 900
        if daily:
            metrics["daily"] = daily
        profiles = dict(close=rows[-1][2],samples=samples)
        with db:
            db.execute("UPDATE runs SET profiles=NULL WHERE profiles IS NOT NULL")
            db.execute("INSERT OR REPLACE INTO runs VALUES(?,?,?,?,NULL)",
                       (day,version,history.encode(metrics),history.encode(profiles)))
    return 900


def report(root):
    try:
        with closing(read(root/FILE)) as db:
            row = db.execute("""SELECT day,metrics,review,
                (SELECT count(*) FROM runs WHERE review IS NULL)
                FROM runs ORDER BY day DESC LIMIT 1""").fetchone()
            if row:
                clocks = json.loads(row[1])
                audit_daily = clocks.pop("daily",None)
                return dict(day=row[0], clocks=clocks, audit_daily=audit_daily,
                            review=json.loads(row[2]) if row[2] else None,pending=row[3])
    except (sqlite3.Error,OSError,ValueError):
        return None


async def review(root):
    from app.services import ai_research as ai
    from app.services.model_scheduler import scheduler
    if (not (root/FILE).exists() or not os.getenv("DASHBOARD_QWEN_HOST") or
            history.target(datetime.now(timezone.utc)) is None or (root/"pause-ai").exists()
            or scheduler.pending or scheduler.active.total()):
        return 180
    with closing(sqlite3.connect(root/FILE,timeout=1)) as db:
        row = db.execute("""SELECT day,version,metrics FROM runs
            WHERE review IS NULL ORDER BY day LIMIT 1""").fetchone()
        if row:
            metrics = json.loads(row[2])
            extra = {}
            if "daily" in metrics:
                extra["profit_risk"] = ai.option(["costs","drawdown","few_trades","uncertain"])
            answer = await ai.ask("history_review",
                "Audit retrospective QQQ 0.5% adverse excursion forecasts. Brier lower is better, "
                "baseline is seasonal. Bins are count, predicted, observed. Coverage target .90. "
                "Boosted is also Brier. Breach target .05, tail_count is valid trials. "
                "If daily supplied, identify main risk in one-spread-per-day modeled net results. "
                "Stressed doubles slippage. Skips earn zero. Missing intervals mean insufficient data. "
                "Drift is latest 20 minus prior Brier. Identify main calibration issue and "
                "strongest skeptical objection. Never promote a model.",
                metrics,dict(**extra,calibration=ai.option(["coverage","bins","drift","uncertain"]),
                    skeptic=ai.option(["baseline","dependence","outliers","limited_sample","uncertain"])))
            with db:
                db.execute("UPDATE runs SET review=? WHERE day=? AND version=? AND review IS NULL",
                           (history.encode(answer),row[0],row[1]))
    return 300


def snapshot(root, at, spot, rows, context):
    date = exchange_date(at)
    session = get_market_session(MarketCalendar.NYSE,date)
    if not session or (session.market_close-session.market_open).total_seconds()!=23400:
        return None
    elapsed = (at-session.market_open).total_seconds()
    clock = next((k for n,k in lab.CLOCKS.items() if 0<=elapsed-300*n<60),None)
    candidates = [r for r in rows if r["expiry"]==str(date)]
    if not clock or not candidates:
        return None
    with closing(read(root/FILE)) as db:
        row = db.execute("SELECT day,profiles,metrics FROM runs WHERE profiles IS NOT NULL").fetchone()
    days = sorted(d for d in history.days(date) if d < date)
    if not row or row[0]!=str(days[-1]):
        return None
    profiles = json.loads(row[1])
    move = spot/profiles["close"]-1
    f, peers = lab.predict(profiles["samples"][clock],move)
    score = json.loads(row[2])[clock]
    cases = [lab.stress(r,spot,peers,f) for r in candidates]
    weak = score["brier"] >= score["baseline"] or score["coverage"] < .85
    for c,r in zip(cases,candidates,strict=True):
        # Frozen counterfactual only. A reversal hurts a bullish put credit
        # on an up day or a bearish call credit on a down day.
        if r.get("strategy") in ("bull_put","bear_call"):
            exposed = move*(1 if r["strategy"]=="bull_put" else -1)>0
            c["boost_skip"] = exposed and f["boosted"] > f["base"]
        if weak:
            c["flags"].append("validation weak")
            c["status"] = "Wait"
    return dict(clock=clock, prior=row[0], move=move, forecast=f, cases=cases,
                positioning=lab.positioning(candidates,spot),
                relative=(context.get("index_futures") or {}).get("relative_5m_pp"))


def attach(root, at, spot, rows, context):
    try:
        return snapshot(root,at,spot,rows,context)
    except (sqlite3.Error,OSError,ValueError,KeyError,TypeError,ArithmeticError,IndexError):
        return None


def outcomes(db):
    """Compare the first eligible 0DTE row with the same row after shadow abstention."""
    from app.services.desk_evidence import settlement
    dates, original, guarded = set(), [], []
    latest = None
    paired = {}
    for raw, close in db.execute("""SELECT body,close FROM studies
            WHERE slot%12 IN (0,6) ORDER BY slot DESC LIMIT 240"""):
        body = json.loads(raw)
        panel = body.get("context",{}).get("lab")
        if not panel:
            continue
        if latest is None:
            latest = dict(at=body["at"],panel=panel)
        if not close:
            continue
        cases = {c["rank"]: c for c in panel["cases"]}
        row = next((r for r in body["rows"] if r["rank"] in cases and not r["failures"]),None)
        if row is None:
            continue
        dates.add(body["day"])
        value = settlement(row,close)-max(0,.65*len(row["legs"])-row["commission"])-len(row["legs"])
        case = cases[row["rank"]]
        if "boost_skip" in case:
            # Descending slots. Last assignment retains earliest eligible decision.
            paired[body["day"]] = (value,case["boost_skip"])
        original.append(value)
        guarded.append(None if cases[row["rank"]]["flags"] else value)
    comparison = None
    if paired:
        base = sum(x for x,_ in paired.values())
        kept = sum(x for x,skip in paired.values() if not skip)
        comparison = dict(days=len(paired),skips=sum(skip for _,skip in paired.values()),
                          base=round(base,2),kept=round(kept,2))
    return dict(boost=comparison,latest=latest,days=len(dates),count=len(original),skips=guarded.count(None),
                original=sum(original)/len(original) if original else None,
                guarded=sum(x or 0 for x in guarded)/len(guarded) if guarded else None)
