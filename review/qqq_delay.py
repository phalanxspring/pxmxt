"""Offline QQQ execution timing. Delayed quotes are marks, never guaranteed fills."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime
from functools import lru_cache
import json
from pathlib import Path
from statistics import median
import sys

from app.services.execution_evidence import FILE as SECONDS
from app.services.paper_archive import FILE as PAPER_SECONDS
from review import qqq_edge as e
from review.qqq_audit import price, waterfall
from review.qqq_gates import gates
from review.qqq_scenarios import close_time, contract


def mark(legs, lookup, start, end, opening):
    """First complete post-delay sample. Bound even the end of each capture second."""
    reasons = Counter()
    for second in range(int(start)+1, int(end)):
        points = lookup(second)
        if points is None:
            continue
        reasons["no_contract"] += 1
        if not any(name in points for name,_ in legs):
            continue
        reasons["partial"] += 1
        if not all(name in points for name,_ in legs):
            continue
        reasons["invalid_or_unsynchronized"] += 1
        books = {}
        try:
            for name,_ in legs:
                stamp,bid,ask,bs,az = points[name]
                if (not all(map(e.finite,(stamp,bid,ask,bs,az))) or not bid < ask
                        or not max(start,second-1) < stamp < second+1 or min(bs,az)<1):
                    raise ValueError
                books[name] = stamp,bid,ask,min(bs,az)
            times = [v[0] for v in books.values()]
            if max(times)-min(times) > .25:
                continue
            cash,_,fees,impact = price(legs,books,opening,start,second+1)
            return "matched",round(cash-fees-impact,2)
        except (TypeError,ValueError):
            continue
    return next(reversed(reasons), "no_sample"), None


def summarize(rows):
    return dict(n=len(rows), median_seconds=median(t for t,_,_ in rows),
                adverse_count=sum(v>0 for _,v,_ in rows),
                favorable_count=sum(v<0 for _,v,_ in rows),
                signed_adverse_dollars=round(sum(v for _,v,_ in rows),2),
                recorded_net=round(sum(net for _,_,net in rows),2))


def receipt(r, decided, signal, root_symbol="QQQ"):
    gates(r,decided,signal)
    contract(r,root_symbol=root_symbol)
    waterfall(r)
    x = r["x"]
    if (not all(e.finite(x[k]) for k in ("trigger","trigger_net","entry_delay","exit_delay","exit_drift"))
            or not r["entered"] <= x["trigger"] < r["closed"] <= close_time(r["day"])
            or abs(x["trigger_net"]-r["net"]-x["exit_drift"]) > .005
            or abs(r["entered"]-decided-x["entry_delay"]) > .001
            or abs(r["closed"]-x["trigger"]-x["exit_delay"]) > .001):
        raise ValueError
    return dict(entry=x["cash"]-x["opening_cost"],
                exit=r["net"]-x["cash"]+x["opening_cost"])


def replay(rows, signals, lookup, *, root_symbol="QQQ"):
    timing = defaultdict(list)
    outcomes = defaultdict(Counter)
    paired = defaultdict(list)
    invalid = 0
    next_entry = {}
    for r in sorted(rows, key=lambda r:r["entered"], reverse=True):
        key = r["day"],r["style"]
        boundary = next_entry.get(key,close_time(r["day"]))
        next_entry[key] = r["entered"]
        try:
            decided,terms = signals[key+(r["slot"],)]
            original = receipt(r,decided,json.loads(terms),root_symbol)
        except (KeyError,TypeError,ValueError,OverflowError):
            invalid += 1
            continue
        x = r["x"]
        for side in ("entry","exit"):
            delay = x[side+"_delay"]
            bucket = "up to 1s" if delay<=1 else "1 to 3s" if delay<=3 else "over 3s"
            source = "stream" if x.get(side+"_source")=="stream" else "other"
            event = delay,x[side+"_drift"],r["net"]
            for group in (side, side+" "+source, side+" "+bucket):
                timing[group].append(event)
            if lookup is None:
                continue
            opening = side=="entry"
            anchor = r["entered"] if opening else r["closed"]
            limit = min(x["trigger"],close_time(r["day"])-1200) if opening else boundary
            marks = {}
            for wait in (1,3,5):
                start = anchor+wait
                end = min(start+4,limit)
                label = f"{side} +{wait}s"
                if int(end) <= int(start)+1:
                    outcomes[label]["window_cut_short"] += 1
                    continue
                state, value = mark(x["legs"],lookup,start,end,opening)
                outcomes[label][state] += 1
                if value is not None:
                    marks[wait] = round(value-original[side],2)
            if len(marks)==3:
                paired[side].append(marks)
    return dict(closes=len(rows), invalid=invalid, timing={k:summarize(v) for k,v in timing.items()},
                coverage=outcomes, common_sample={side:dict(n=len(v),
                    net_change={str(w):round(sum(m[w] for m in v),2) for w in (1,3,5)})
                    for side,v in paired.items()})


def portfolio_reports(root,start,end,lookup):
    reports = {}
    for name,arms in ((e.FILE,("QQQ",)),(e.STUDY,e.ARMS)):
        groups,_ = e.load(root,name,arms,start,end)
        with closing(e.read(root/name)) as db:
            for arm in arms:
                signals = {(d,s,t):(at,x) for d,s,t,at,x in db.execute(
                    "SELECT day,style,slot,decided,terms FROM signals "
                    "WHERE symbol=? AND day BETWEEN ? AND ? AND state='entered'",
                    (arm,str(start),str(end)))}
                reports[arm] = replay(groups[arm],signals,lookup)
    return reports


def run(root,start,end,*,books=False,paper_books=False):
    if books and paper_books:
        raise ValueError("Choose one source")
    if not start<=end<datetime.now(e.ET).date() or (not paper_books and end>date(2026,12,29)):
        raise ValueError("Outside authorized study period")
    if not (books or paper_books):
        return portfolio_reports(root,start,end,None)
    with closing(e.read(root/(PAPER_SECONDS if paper_books else SECONDS))) as db:
        @lru_cache(maxsize=8192)
        def lookup(second):
            hit = db.execute("SELECT body FROM seconds WHERE at=?",(second,)).fetchone()
            if hit:
                return {k:v for k,v in json.loads(hit[0]).items() if k.startswith("QQQ   ")}
        return portfolio_reports(root,start,end,lookup)


if __name__=="__main__":
    print(json.dumps(run(Path(sys.argv[1]),date.fromisoformat(sys.argv[2]),
                         date.fromisoformat(sys.argv[3]),books=sys.argv[4:]==["--books"],
                         paper_books=sys.argv[4:]==["--paper-books"]),
                     indent=2,allow_nan=False))
