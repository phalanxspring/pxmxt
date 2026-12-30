"""Reproduce completed screens, simulate package size and publish private scenarios."""
from collections import Counter, defaultdict
from contextlib import closing, nullcontext
from datetime import date, datetime, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from app.analytics.session_paper import Contract, screen
from app.services import paper_lab as lab, scan_evidence
from app.services.paper_archive import FILE as ARCHIVE
from review import qqq_edge as edge
from review.paper_close import eligible
from review.package_fills import replay
from review.shadow_engine import load_trials


def funnel(root, session, symbol, db):
    books, reasons = Counter(), defaultdict(Counter)
    stats = dict(scans=0, reproduced=0, missing=0, mismatched=0, unavailable=0)
    day = str(session.session_date)
    for slot,state,details in db.execute("SELECT slot,state,details FROM scans WHERE day=? AND symbol=?",
                                         (day,symbol)):
        stats["scans"] += 1
        if state not in ("reviewed","no model review","no eligible candidates"):
            stats["unavailable"] += 1
            continue
        path = root/scan_evidence.FOLDER/f"{slot}-{symbol}.json"
        if not path.is_file():
            stats["missing"] += 1
            continue
        audit = {}
        try:
            d = json.loads(path.read_bytes())
            if (d["slot"]!=slot or d["symbol"]!=symbol or int(d["at"]//300)!=slot
                    or not session.market_open.timestamp()<=d["at"]<session.market_close.timestamp()):
                raise ValueError
            best = screen(symbol,session,d["at"],d["spot"],d["spot_at"],
                          [Contract(**q) for q in d["contracts"]],audit=audit)
            stored = json.loads(details)
            if ({k:v["legs"] for k,v in best.items()} != d["picks"]
                    or set(stored)-{"_index"}!=set(best)):
                raise ValueError
            final = {}
            for style in best:
                decision = stored[style]
                verdict = d["verdicts"].get(style)
                if decision == "pending":
                    row = db.execute("SELECT state FROM signals WHERE day=? AND slot=? AND symbol=? AND style=?",
                                     (day,slot,symbol,style)).fetchone()
                    decision = row[0] if row else "missing signal"
                if verdict=="skip":
                    decision = "Qwen skipped"
                elif verdict!="include":
                    decision = "no review"
                elif decision.startswith("limit:"):
                    decision = "risk limit"
                elif decision not in ("entered","expired signal","failed recheck","already active",
                                       "pending","missing signal"):
                    decision = "unknown outcome"
                final[style] = decision
        except (OSError, TypeError, KeyError, AttributeError, ArithmeticError, ValueError):
            stats["mismatched"] += 1
            continue
        stats["reproduced"] += 1
        books.update(audit["books"])
        if not audit["fresh_spot"]:
            books["stale or invalid underlying"] += 1
        if not audit["in_window"]:
            books["outside entry window"] += 1
        for style,counts in audit["candidates"].items():
            passed = counts.pop("qualified",0)
            reasons[style].update(counts)
            if passed:
                reasons[style]["qualified but outranked"] += passed-1
                reasons[style][final[style]] += 1
    return dict(stats,books=dict(books),decisions={k:dict(v) for k,v in reasons.items()})


def managed(root, day):
    counts = {arm:defaultdict(Counter) for arm in edge.ARMS}
    with closing(edge.read(root/edge.STUDY)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cases'").fetchone():
            return counts
        signals = {(arm,slot,style):state for arm,slot,style,state in db.execute(
            "SELECT symbol,slot,style,state FROM signals WHERE day=?",(str(day),))}
        for slot,style,raw in db.execute("SELECT slot,style,states FROM cases WHERE day=?",(str(day),)):
            states = json.loads(raw)
            for arm in edge.ARMS:
                state = states.get(arm)
                if state=="include":
                    state = signals.get((arm,slot,style),"missing signal")
                    if state.startswith("limit:"):
                        state = "risk limit"
                    elif state not in ("entered","expired signal","failed recheck","already active",
                                        "pending","missing signal"):
                        state = "unknown outcome"
                elif state not in ("skip","expired","busy","capacity","no review"):
                    state = "unknown outcome"
                counts[arm][style][state] += 1
    return counts


def report(root, day, now):
    session = eligible(day,now)
    end = session.market_close.timestamp()
    archive = (root/ARCHIVE).is_file()
    portfolios, screens = {}, {}
    if (root/edge.FILE).is_file():
        with closing(edge.read(root/edge.FILE)) as db:
            for symbol in ("QQQ","NDX"):
                screens[symbol] = funnel(root,session,symbol,db)
    with (closing(edge.read(root/ARCHIVE)) if archive else nullcontext()) as db:
        @lru_cache(maxsize=2048)
        def lookup(second):
            row = db.execute("SELECT captured,body,missing FROM seconds WHERE at=?",(second,)).fetchone()
            if row:
                return row[0], json.loads(row[1]), json.loads(row[2])

        for file, symbols in ((edge.FILE,("QQQ","NDX")),(edge.STUDY,edge.ARMS)):
            if not (root/file).is_file():
                continue
            groups, issues = load_trials(root,session,end,file,symbols)
            decisions = managed(root,day) if file==edge.STUDY else {}
            for arm in (("operational",) if file==edge.FILE else symbols):
                rows = [r for r in groups[arm] if r["closed"] is not None]
                cases = [dict(underlying=r["underlying"],entered=r["entered"],
                              **{k:v for k,v in r["contract"].items() if k!="day"}) for r in rows]
                fills = [replay(rows,lookup,n,ahead,end) for n in (1,3,5) for ahead in (0,1)] if archive else []
                portfolios[arm] = dict(invalid=issues[arm],unsettled=len(groups[arm])-len(rows),
                                       fills=fills,cases=cases,decisions=decisions.get(arm,{}))
    return lab.Report(day=str(day),archive=archive,screens=screens,portfolios=portfolios)


def publish(root,day):
    data = report(root,day,datetime.now(timezone.utc))
    raw = data.model_dump_json().encode()
    if len(raw)>2_000_000 or not data.portfolios:
        raise ValueError("incomplete report or oversize")
    lab.FOLDER.mkdir(mode=0o700,parents=True,exist_ok=True)
    with NamedTemporaryFile(dir=lab.FOLDER, delete=False) as temp:
        temp.write(raw)
    os.replace(temp.name,lab.FOLDER/f"{day}.json")


if __name__ == "__main__":
    publish(Path(sys.argv[1]),date.fromisoformat(sys.argv[2]))
