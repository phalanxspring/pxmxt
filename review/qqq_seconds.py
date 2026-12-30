"""Offline, completed QQQ simulations only. Never alter execution or model state."""
from collections import Counter, deque
from contextlib import closing
from datetime import date, datetime
from functools import lru_cache
import json
from math import ceil
from pathlib import Path
from statistics import median
import sys

from app.services.paper_archive import FILE as ARCHIVE
from review import qqq_edge as edge
from review.qqq_audit import price
from review.qqq_delay import receipt

RULES = ("half_stop", "confirmed", "adaptive", "profit_lock")
DELAYS = (.25, 1, 3, 5)


def observe(row, second, sample):
    """A mark is eligible only after every leg was observed and captured."""
    if sample is None:
        return "missing_second", None
    captured, quotes, missing = sample
    x = row["x"]
    if not edge.finite(captured) or not second <= captured < second+1:
        return "bad_clock", None
    if not row["entered"] < captured < x["trigger"]:
        return "outside", None
    books = {}
    for name,_ in x["legs"]:
        if name in missing:
            return "feed_gap", None
        if name not in quotes:
            return "absent_leg", None
        try:
            stamp,bid,ask,bs,az = quotes[name]
        except (ValueError,TypeError):
            return "invalid", None
        if (not all(map(edge.finite,(stamp,bid,ask,bs,az)))
                or not 0 < bid < ask or min(bs,az)<1):
            return "invalid", None
        if not 0<=captured-stamp<1 or stamp<=row["entered"]:
            return "stale", None
        books[name] = stamp,bid,ask,min(bs,az)
    stamps = [b[0] for b in books.values()]
    if max(stamps)-min(stamps)>.25:
        return "skew", None
    cash,_,fee,impact = price(x["legs"],books,False,row["entered"],captured)
    return "valid", (captured,min(stamps),round(x["cash"]-x["opening_cost"]+cash-fee-impact,2))


def triggers(points, stop, target):
    """First hit per rule. Noise uses only prior consecutive observed changes."""
    found = {}
    changes = deque(maxlen=30)
    last = None
    peak = 0
    for t,oldest,net in points:
        if last is None or int(t)!=int(last[0])+1 or t-last[0]>1.5:
            last = None
            changes.clear()
            peak = 0
        peak = max(peak,net)
        hard = net <= -stop
        half = net <= -stop/2
        # Noise can relax the early stop only to 80% of the original limit.
        band = min(.8*stop, .5*stop + 2*median(changes)) if len(changes)>=5 else None
        if half:
            found.setdefault("half_stop",t)
        if hard or (half and last and last[2]<=-stop/2):
            found.setdefault("confirmed",t)
        if hard or (band is not None and net <= -band):
            found.setdefault("adaptive",t)
        if hard or (peak>=target/2 and net<=peak/2):
            found.setdefault("profit_lock",t)
        if last:
            changes.append(abs(net-last[2]))
        last = t,oldest,net
    return found


def delayed(points, hit, latency):
    # Latency starts at capture. Require new source times on BOTH legs.
    for t,oldest,net in points:
        if t>hit+latency+2:
            break
        if oldest>hit+latency:
            return net
    return None


def simulate(row, lookup):
    x = row["x"]
    counts = Counter()
    points = []
    for second in range(int(row["entered"])+1, ceil(x["trigger"])):
        reason,point = observe(row,second,lookup(second))
        if reason!="outside":
            counts[reason] += 1
        if point is not None:
            points.append(point)
    hits = triggers(points,x["stop"],x["target"])
    results = {rule:{delay:delayed(points,t,delay) for delay in DELAYS}
               for rule,t in hits.items()}
    return dict(day=row["day"], net=row["net"], legs=row["legs"], counts=counts,
                marks=len(points), results=results)


def score(matches):
    if not matches:
        return None
    changes = [round(net-r["net"],2) for r,net in matches]
    return dict(n=len(matches), sessions=len({r["day"] for r,_ in matches}),
                original=round(sum(r["net"] for r,_ in matches),2),
                alternative=round(sum(net for _,net in matches),2),
                delta=round(sum(changes),2),
                stressed_delta=round(sum(changes)-sum(r["legs"] for r,_ in matches),2),
                original_wins=sum(r["net"]>0 for r,_ in matches),
                alternative_wins=sum(net>0 for _,net in matches),
                losses_avoided=sum(r["net"]<0<=net for r,net in matches),
                winners_lost=sum(net<=0<r["net"] for r,net in matches))


def summarize(rows):
    counts = Counter()
    for r in rows:
        counts.update(r["counts"])
    out = dict(verified=len(rows), unobserved=sum(not r["marks"] for r in rows),
               seconds=counts, rules={})
    for rule in RULES:
        hits = [r for r in rows if rule in r["results"]]
        common = [r for r in hits if all(v is not None for v in r["results"][rule].values())]
        out["rules"][rule] = dict(triggered=len(hits), common=len(common),
            by_delay={str(d):score([(r,r["results"][rule][d]) for r in hits
                                     if r["results"][rule][d] is not None]) for d in DELAYS},
            matched_delays={str(d):score([(r,r["results"][rule][d]) for r in common]) for d in DELAYS})
    return out


def comparison(rows):
    """Complete observed paths only. No trigger retains the recorded managed exit."""
    days = {}
    rejected = Counter()
    for r in rows:
        if not r["marks"] or sum(r["counts"].values())!=r["marks"]:
            rejected["incomplete"] += 1
            continue
        if any(v[1] is None for v in r["results"].values()):
            rejected["unpriced_trigger"] += 1
            continue
        totals = days.setdefault(r["day"],Counter())
        totals["fills"] += 1
        for rule in RULES:
            if rule in r["results"]:
                totals[rule] += round(r["results"][rule][1]-r["net"]-r["legs"],2)
                totals[rule+"_hits"] += 1
    dates = sorted(days)
    selections = []
    for i,day in enumerate(dates):
        if i<20:
            continue
        prior = [days[d] for d in dates[max(0,i-60):i]]
        candidates = {}
        for rule in RULES:
            if sum(v[rule+"_hits"] for v in prior)<20 or sum(v[rule+"_hits"]>0 for v in prior)<10:
                continue
            interval = edge.interval([v[rule] for v in prior])
            if interval and interval[0]>0:
                candidates[rule] = interval[0]
        choice = max(candidates,key=candidates.get) if candidates else "unchanged"
        selections.append(dict(day=day, choice=choice, stressed_delta=round(days[day][choice],2)))
    return dict(eligible_sessions=len(days), eligible_fills=sum(t["fills"] for t in days.values()),
                exclusions=rejected, additional_dates_minimum=max(0,20-len(days)),
                prior_only=selections)


def study(root,start,end):
    if not start<=end<datetime.now(edge.ET).date():
        raise ValueError("Only completed Eastern dates")
    if not (root/ARCHIVE).is_file():
        return {"status":"no paper archive","portfolios":{}}
    report = dict(start=str(start),end=str(end),status="no usable marks",portfolios={})
    with closing(edge.read(root/ARCHIVE)) as db:
        @lru_cache(maxsize=4096)
        def lookup(second):
            hit = db.execute("SELECT captured,body,missing FROM seconds WHERE at=?",(second,)).fetchone()
            if hit:
                return hit[0],json.loads(hit[1]),json.loads(hit[2])
        for file,arms in ((edge.FILE,("QQQ",)),(edge.STUDY,edge.ARMS)):
            if not (root/file).is_file():
                for arm in arms:
                    report["portfolios"][arm] = {"status":"missing ledger"}
                continue
            groups,coverage = edge.load(root,file,arms,start,end)
            with closing(edge.read(root/file)) as ledger:
                for arm in arms:
                    signals = {(d,s,t):(at,x) for d,s,t,at,x in ledger.execute(
                        "SELECT day,style,slot,decided,terms FROM signals "
                        "WHERE symbol=? AND day BETWEEN ? AND ? AND state='entered'",
                        (arm,str(start),str(end)))}
                    rows = []
                    for row in groups[arm]:
                        try:
                            at,raw = signals[row["day"],row["style"],row["slot"]]
                            receipt(row,at,json.loads(raw))
                        except (KeyError,TypeError,ValueError,OverflowError):
                            continue
                        rows.append(simulate(row,lookup))
                    if any(r["marks"] for r in rows):
                        report["status"]="observations available"
                    report["portfolios"][arm] = dict(coverage=coverage[arm],
                        excluded_receipts=len(groups[arm])-len(rows),
                        comparison=comparison(rows),**summarize(rows))
    return report


if __name__=="__main__":
    print(json.dumps(study(Path(sys.argv[1]),date.fromisoformat(sys.argv[2]),
                           date.fromisoformat(sys.argv[3])),allow_nan=False,indent=2))
