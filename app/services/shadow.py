"""Read-only market inputs. No import from this module in live ranking or execution."""
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from math import isfinite, sqrt
import os
import sqlite3
from statistics import mean, stdev
import time
import zlib

from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import exchange_date
from app.services import ai_research as ai
from app.services.session_preview import session_window

VERSION = "qqq-5m-v1"
MIN_DAYS = 20
MIN_COVERAGE = .8
WINDOW = 60
BAD = (KeyError, TypeError, IndexError, ValueError, ArithmeticError, AttributeError,
       OSError, EOFError, zlib.error)


def ledger(root):
    path = root/"shadow-v1.sqlite"
    os.close(os.open(path, os.O_RDWR | os.O_CREAT, 0o600))
    db = sqlite3.connect(path, timeout=1)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS frames(slot INTEGER PRIMARY KEY, day TEXT, data TEXT);
        CREATE INDEX IF NOT EXISTS sessions ON frames(day,slot);
        CREATE TABLE IF NOT EXISTS forecasts(slot INTEGER PRIMARY KEY, created REAL, data TEXT);
        CREATE TABLE IF NOT EXISTS summaries(id TEXT PRIMARY KEY, created REAL, data TEXT);
    """)
    return db


def read(path):
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=1)


def dump(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":"))


def frame(data, slot):
    at = datetime.fromisoformat(data["at"])
    day = exchange_date(at)
    session = get_market_session(MarketCalendar.NYSE, day)
    if (at.utcoffset() is None or int(at.timestamp())//300 != slot or not session
            or not session.market_open <= at < session.market_close):
        raise ValueError("Invalid observation")
    spot = data["chain"]["underlying_price"]
    if data["chain"].get("underlying_symbol", "QQQ") != "QQQ":
        raise ValueError("Wrong underlying")
    if not isfinite(spot) or spot <= 0:
        raise ValueError("Invalid underlying")
    phase = ("open" if at-session.market_open < timedelta(hours=1)
             else "close" if session.market_close-at <= timedelta(hours=1) else "mid")
    rows = ai.features(data)
    ids = {}
    for r, original in zip(rows, data["forecasts"][:25], strict=True):
        rank = r["rank"]
        if (type(rank) is not int or rank < 1 or rank in ids or not 0 <= r["dte"] <= 60
                or not 0 < r["loss"] or r["spread"] < 0 or r["size"] < 0):
            raise ValueError("Invalid candidate")
        ids[rank] = sha256(dump([(x["id"], x["side"]) for x in original["legs"]]).encode()).hexdigest()
    marks = {}
    if data.get("prior_slot") == slot-1:
        for m in data.get("marks", []):
            rank, pnl = m["rank"], m["midpoint_pnl"]
            if type(rank) is not int or rank in marks or (pnl is not None and
                    (type(pnl) not in (int, float) or not isfinite(pnl))):
                raise ValueError("Invalid mark")
            marks[rank] = pnl
    return str(day), dump(dict(at=at.timestamp(), phase=phase, spot=spot, rows=rows,
                               ids=ids, marks=marks, pricing=data.get("model", "unknown")))


def ingest(root, db):
    with closing(read(root/"samples.sqlite")) as src:
        last = db.execute("SELECT coalesce(max(slot),0) FROM frames").fetchone()[0]
        slots = src.execute("""SELECT slot FROM samples WHERE slot>? AND payload IS NOT NULL
                               ORDER BY slot LIMIT 33""", (last,)).fetchall()
        batch = []
        for slot, in slots[:32]:
            try:
                day, body = frame(ai.read_sample(src, slot), slot)
            except BAD:
                day, body = None, None
            batch.append((slot, day, body))
        with db:
            db.executemany("INSERT OR IGNORE INTO frames VALUES(?,?,?)", batch)
    return len(slots) <= 32


def regime(frames, slot):
    window = [frames.get(i) for i in range(slot-3, slot+1)]
    if not all(window) or len({f.get("day") for f in window}) != 1:
        return None
    moves = []
    for a, b in zip(window, window[1:]):
        if not 270 <= b["at"]-a["at"] <= 330:
            return None
        moves.append(b["spot"]/a["spot"]-1)
    change = window[-1]["spot"]/window[0]["spot"]-1
    trend = "up" if change > .001 else "down" if change < -.001 else "flat"
    vol = "high" if sqrt(sum(m*m for m in moves)) >= .003 else "low"
    return (window[-1]["phase"], trend, vol)


def cohort(f, r, state):
    d = r["dte"]
    bucket = "0" if not d else "1-7" if d <= 7 else "8-30" if d <= 30 else "31-60"
    return (f["pricing"], r["strategy"], bucket,
            "tight" if r["spread"] <= .1 and r["size"] >= 5 else "thin", *state)


def outcome(f, later, rank):
    if not later or later.get("day") != f.get("day") or not 270 <= later["at"]-f["at"] <= 330:
        return None
    return later["marks"].get(str(rank))


def train(frames):
    # One first observation per contract combination, session and cohort.
    groups = defaultdict(lambda: defaultdict(list))
    seen = set()
    for slot, f in sorted(frames.items()):
        state = regime(frames, slot)
        if not state:
            continue
        for r in f["rows"]:
            key = cohort(f, r, state)
            identity = (key, f["day"], f["ids"][str(r["rank"])])
            if identity in seen:
                continue
            seen.add(identity)
            pnl = outcome(f, frames.get(slot+1), r["rank"])
            groups[key][f["day"]].append(None if pnl is None else pnl/r["loss"])
    memory = {}
    for key, days in groups.items():
        daily, wins = [], []
        total = count = 0
        for values in days.values():
            valid = [v for v in values if v is not None]
            count += len(valid)
            total += len(values)
            if valid:
                daily.append(mean(valid))
                wins.append(mean(v > 0 for v in valid))
        n = len(daily)
        memory[key] = dict(days=n, matched=count, total=total, coverage=count/total,
                           probability=(sum(wins)+2)/(n+4) if n else None,
                           edge=mean(daily) if n else None,
                           se=stdev(daily)/sqrt(n) if n > 1 else None)
    return memory


def predict(frames, slot, memory):
    f = frames[slot]
    state = regime(frames, slot)
    rows = []
    losses = {r["rank"]: r["loss"] for r in f["rows"]}
    for r in sorted(f["rows"], key=lambda item: item["rank"]):
        key = cohort(f, r, state) if state else None
        stats = memory.get(key, {})
        reason = ("missing regime" if not state else "few sessions" if stats.get("days", 0) < MIN_DAYS
                  else "low coverage" if stats["coverage"] < MIN_COVERAGE else "matched")
        rows.append(dict(rank=r["rank"], shadow=r["rank"], strategy=r["strategy"],
                         dte=r["dte"], reason=reason, **stats))
    # Disjoint adjacent swaps only. Never move an unmatched row or introduce a candidate.
    i = 0
    while i+1 < len(rows):
        a, b = rows[i:i+2]
        if (a["reason"] == b["reason"] == "matched" and b["rank"] == a["rank"]+1
                and b["edge"]-2*b["se"] > max(0, a["edge"]+2*a["se"])
                and b["probability"] > a["probability"]
                and losses[b["rank"]] <= losses[a["rank"]]):
            a["shadow"], b["shadow"] = b["rank"], a["rank"]
            a["reason"] = "lower risk-adjusted evidence"
            b["reason"] = "higher return and positive rate"
            i += 2
        else:
            i += 1
    return dict(at=f["at"], regime=state, rows=rows)


def history(db, day):
    cursor = db.execute("""SELECT slot,day,data FROM frames WHERE day IN
        (SELECT DISTINCT day FROM frames WHERE day<? ORDER BY day DESC LIMIT ?)
        ORDER BY slot""", (day, WINDOW))
    return {s:dict(json.loads(body), day=d) for s, d, body in cursor}


def decisions(root, frames, cutoff):
    """Link versioned choices separately. No historical choice trains the challenger."""
    picks = {}
    if not frames:
        return picks
    sources = [
        ("prospective", "ai-research.sqlite",
         "SELECT slot,created,body FROM reports WHERE kind='review' AND slot BETWEEN ? AND ?"),
        ("replay", "backfill.sqlite",
         """SELECT CAST(substr(key,8) AS INTEGER),completed,result FROM jobs
         WHERE scope='qqq' AND key GLOB 'review-*' AND completed IS NOT NULL
         AND observed>=?*300 AND observed<(?+1)*300""")]
    for lane, name, query in sources:
        if not (root/name).exists() or (lane == "replay" and len(frames) == 1 and cutoff <= (max(frames)+1)*300):
            continue
        with closing(read(root/name)) as source:
            for slot, created, text in source.execute(query, (min(frames), max(frames))):
                if slot not in frames or created >= cutoff:
                    continue
                f = frames[slot]
                try:
                    report = json.loads(text)
                    if (created < f["at"] or datetime.fromisoformat(report["at"]).timestamp() != f["at"]
                            or any(any(r[k] != a[k] for k in r)
                                   for r, a in zip(f["rows"], report["rows"], strict=True))):
                        continue
                    if lane == "prospective" and created >= (slot+1)*300:
                        continue
                    rank = report["pick"]
                    if type(rank) is not int or (rank and str(rank) not in f["ids"]):
                        continue
                    picks[slot, lane] = (rank, report["model"], report.get("prompt_version", "unknown"))
                except BAD:
                    continue
    return picks


def calibration(predictions):
    bins = defaultdict(list)
    for p, y in predictions:
        bins[min(4, int(p*5))].append((p, y))
    return dict(n=len(predictions), baseline=.25 if predictions else None,
                brier=mean((p-y)**2 for p, y in predictions) if predictions else None,
                bins=[dict(bin=k, n=len(v), forecast=mean(p for p, _ in v),
                           actual=mean(y for _, y in v)) for k, v in sorted(bins.items())])


def evaluate(db, frames, picks):
    groups = defaultdict(list)
    strata = defaultdict(lambda: defaultdict(list))
    forecasts = {}
    if frames:
        for slot, created, body in db.execute(
                "SELECT slot,created,data FROM forecasts WHERE slot BETWEEN ? AND ? ORDER BY slot",
                (min(frames), max(frames))):
            if slot in frames and frames[slot]["at"] <= created < (slot+1)*300:
                forecasts[slot] = json.loads(body)
    predictions, seen = [], set()
    daily = defaultdict(list)
    eligible = 0
    for slot, f in frames.items():
        later = frames.get(slot+1)
        base = outcome(f, later, 1)
        for lane in ("prospective", "replay"):
            choice = picks.get((slot, lane))
            if not choice:
                continue
            rank, model, prompt = choice
            value = outcome(f, later, rank) if rank else None
            groups[lane, model, prompt].append((rank, value, base))
            state = regime(frames, slot)
            if rank and state and value is not None and base is not None:
                r = next(x for x in f["rows"] if x["rank"] == rank)
                k = (lane, model, prompt, *cohort(f, r, state))
                strata[k][f["day"]].append(value-base)
        if slot not in forecasts:
            continue
        rows = forecasts[slot]["rows"]
        challenger = next((r["rank"] for r in rows if r["shadow"] == 1), None)
        if challenger:
            eligible += 1
            value = outcome(f, later, challenger)
            if base is not None and value is not None:
                daily[f["day"]].append(value-base)
                choice = picks.get((slot, "prospective"))
                if choice and choice[0]:
                    rank, model, prompt = choice
                    qwen = outcome(f, later, rank)
                    if qwen is not None:
                        groups["shadow vs Qwen", model, prompt].append((challenger, value, qwen))
        for row in rows:
            if row["reason"] != "matched" and row["rank"] == row["shadow"]:
                continue
            rank = row["rank"]
            key = f["day"], f["ids"][str(rank)]
            if key in seen:
                continue
            seen.add(key)
            value = outcome(f, later, rank)
            if value is not None:
                predictions.append((row["probability"], int(value > 0)))
    comparisons = []
    for (lane, model, prompt), records in groups.items():
        differences = [a-b for _, a, b in records if a is not None and b is not None]
        comparisons.append(dict(lane=lane, model=model, prompt=prompt, reviews=len(records),
                                abstained=sum(not r for r, _, _ in records), paired=len(differences),
                                delta=mean(differences) if differences else None))
    days = [mean(v) for v in daily.values()]
    strata_rows = []
    for k, observations in sorted(strata.items(), key=lambda x: -len(x[1]))[:24]:
        averages = [mean(vals) for vals in observations.values()]
        strata_rows.append(dict(lane=k[0], model=k[1], prompt=k[2], pricing=k[3],
                                strategy=k[4], dte=k[5], regime=" / ".join(k[6:]),
                                days=len(averages), delta=mean(averages)))
    return dict(calibration=calibration(predictions), comparisons=comparisons, strata=strata_rows,
                days=len(days), eligible=eligible, paired=sum(map(len, daily.values())),
                delta=mean(days) if days else None,
                se=stdev(days)/sqrt(len(days)) if len(days)>1 else None)


def prepare(db, root, now, target, phase):
    day = str(target.session_date)
    key = day+"/"+phase
    if db.execute("SELECT 1 FROM summaries WHERE id=?", (key,)).fetchone():
        return
    frames = history(db, day)
    memory = train(frames)
    cutoff = min(now, target.market_open).timestamp()
    picks = decisions(root, frames, cutoff)
    previous, _ = session_window(target.market_open)
    prior = get_market_session(MarketCalendar.NYSE, exchange_date(previous))
    expected = int((prior.market_close-prior.market_open).total_seconds())//300
    received = sum(f["day"] == str(prior.session_date) for f in frames.values())
    summary = dict(prior=str(prior.session_date), expected=expected, received=received,
                   usable=bool(received >= MIN_COVERAGE*expected and frames and
                               prior.market_close.timestamp()-frames[max(frames)]["at"] <= 600),
                   version=VERSION, phase=phase, target=day, cutoff=cutoff,
                   expires=target.market_close.timestamp(), created=now.timestamp(),
                   sessions=len({f["day"] for f in frames.values()}), samples=len(frames),
                   invalid=db.execute("SELECT count(*) FROM frames WHERE day IS NULL").fetchone()[0],
                   last=max((f["at"] for f in frames.values()), default=None),
                   performance=evaluate(db, frames, picks),
                   memory=[[k, v] for k, v in memory.items()])
    with db:
        db.execute("INSERT OR IGNORE INTO summaries VALUES(?,?,?)", (key, now.timestamp(), dump(summary)))


def tick(root, now):
    if not (root/"samples.sqlite").exists():
        return
    with closing(ledger(root)) as db:
        if not ingest(root, db):
            return
        previous, upcoming = session_window(now)
        target = get_market_session(MarketCalendar.NYSE, exchange_date(upcoming or now))
        closed = get_market_session(MarketCalendar.NYSE, exchange_date(previous))
        if upcoming:
            if now-closed.market_close >= timedelta(minutes=5):
                prepare(db, root, now, target, "close")
            if upcoming-now <= timedelta(hours=1):
                prepare(db, root, now, target, "preopen")
            return
        day = str(target.session_date)
        found = db.execute("SELECT data FROM summaries WHERE id=?", (day+"/preopen",)).fetchone()
        if not found:
            prepare(db, root, now, target, "recovery")
            found = db.execute("SELECT data FROM summaries WHERE id=?", (day+"/recovery",)).fetchone()
        summary = json.loads(found[0])
        slot = int(now.timestamp())//300
        if db.execute("SELECT 1 FROM forecasts WHERE slot=?", (slot,)).fetchone():
            return
        frames = {s:json.loads(body) for s, body in db.execute(
            "SELECT slot,data FROM frames WHERE day=? AND slot BETWEEN ? AND ?", (day, slot-3, slot))}
        if slot not in frames or not 0 <= now.timestamp()-frames[slot]["at"] < 300:
            return
        memory = {tuple(k):v for k, v in summary["memory"]}
        if not summary["usable"]:
            memory = {}
        prediction = predict(frames, slot, memory)
        if not summary["usable"]:
            for row in prediction["rows"]:
                row["reason"] = "incomplete prior session"
        created = time.time()
        if now.timestamp() <= created < (slot+1)*300 and created < summary["expires"]:
            with db:
                db.execute("INSERT OR IGNORE INTO forecasts VALUES(?,?,?)",
                           (slot, created, dump(prediction)))


def status(root, now):
    path = root/"shadow-v1.sqlite"
    if not path.exists():
        return None
    with closing(read(path)) as db:
        row = db.execute("SELECT data FROM summaries WHERE created<=? ORDER BY created DESC,rowid DESC LIMIT 1",
                         (now,)).fetchone()
        if not row:
            return None
        data = json.loads(row[0])
        memory = data.pop("memory")
        data["leaders"] = [dict(strategy=k[1], dte=k[2], regime=" / ".join(k[3:]), **v)
                           for k, v in sorted(memory, key=lambda x: -x[1]["days"])[:12]]
        data["groups"] = len(memory)
        data["ready"] = sum(v["days"] >= MIN_DAYS and v["coverage"] >= MIN_COVERAGE for _, v in memory)
        data["expired"] = now >= data["expires"]
        data["incomplete"] = not data["usable"]
        if data["incomplete"]:
            data["ready"] = 0
        current = db.execute("SELECT data FROM forecasts WHERE slot=? AND created<=?",
                             (int(now)//300, now)).fetchone()
        data["forecast"] = json.loads(current[0]) if current and not data["expired"] else None
        if data["forecast"]:
            slot = int(now)//300
            frame_row = db.execute("SELECT data FROM frames WHERE slot=?", (slot,)).fetchone()
            f = json.loads(frame_row[0])
            pick = decisions(root, {slot:f}, now).get((slot, "prospective"))
            data["forecast"]["qwen"] = pick[0] if pick else None
        return data
