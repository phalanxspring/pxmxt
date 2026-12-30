"""Offline execution-cost experiments. No policy export or broker connection."""
from collections import Counter
from contextlib import closing
from datetime import date, datetime
import json
from pathlib import Path
import sys

from review import qqq_edge as e
from review.qqq_audit import waterfall
from review.qqq_scenarios import contract


def gates(r, decided, signal):
    """Identify entry conditions before looking at realized P/L."""
    x = r["x"]
    if (not all(map(e.finite, (decided, signal["cash"], signal["cost"], signal["ev"],
                               x["stop"], x["target"], x["opening_cost"], x["entry_drift"])))
            or not 0 < r["entered"]-decided <= 15
            or not r["slot"]*300 <= decided < (r["slot"]+1)*300
            or signal["legs"] != x["legs"] or signal["strategy"] != r["style"]
            or x["strategy"] != r["style"] or min(x["stop"], x["target"]) <= 0
            or abs(signal["cash"]-x["cash"]-x["entry_drift"]) > .005):
        raise ValueError("signal mismatch")
    stream = x["entry_source"] == "stream"
    stamps, width, depth = [], 0, []
    for name, _ in x["legs"]:
        t,b,a,n = x["entry_books"][name]
        if (not all(map(e.finite,(t,b,a,n))) or not 0 < b <= a or n < 1
                or t <= decided+.25 or not 0 <= r["entered"]-t <= (2 if stream else 5)):
            raise ValueError("invalid entry book")
        width += (a-b)*100
        stamps.append(t)
        depth.append(n)
    if max(stamps)-min(stamps) > (.25 if stream else 2):
        raise ValueError("unsynchronized legs")
    # Cost of crossing immediately back out at identical displayed prices.
    friction = round(width+2*x["opening_cost"], 2)
    stressed = friction + 2*r["legs"]
    return dict(all=True, signal_ev_positive=signal["ev"] > 0,
                opening_ev_positive=r["ev"] > 0,
                depth_two=min(depth) >= 2, inside_stop=friction < x["stop"],
                half_target=friction <= x["target"]/2,
                stressed_inside_stop=stressed < x["stop"],
                combined=stressed < x["stop"] and friction <= x["target"]/2 and min(depth)>=2), friction


def metrics(rows):
    if not rows:
        return dict(n=0, net=None, stressed_net=None)
    net = round(sum(r["net"] for r in rows),2)
    return dict(n=len(rows), net=net, per_fill=round(net/len(rows),2),
                break_even_extra_cents=round(net/sum(2*r["legs"] for r in rows),4),
                stressed_net=round(net-sum(2*r["legs"] for r in rows),2),
                wins=sum(r["net"]>0 for r in rows),
                entry_drift=round(sum(r["x"]["entry_drift"] for r in rows),2),
                exit_drift=round(sum(r["x"]["exit_drift"] for r in rows),2),
                opening_friction=round(sum(r["friction"] for r in rows),2))


def compare(rows):
    out = {}
    for name in sorted({k for r in rows for k in r["flags"]}):
        kept = [r for r in rows if r["flags"][name]]
        omitted = [r for r in rows if not r["flags"][name]]
        out[name] = dict(**metrics(kept), omitted=len(omitted),
                         avoided=round(-sum(r["net"] for r in omitted if r["net"]<0),2),
                         missed=round(sum(r["net"] for r in omitted if r["net"]>0),2))
    return out


def audit(rows, signals):
    states = Counter(v[0] for v in signals.values())
    issues = Counter()
    verified = []
    keys = set()
    for r in rows:
        key = r["day"],r["style"],r["slot"]
        if key not in signals or signals[key][0] != "entered":
            issues["unlinked_close"] += 1
            continue
        keys.add(key)
        _, decided, terms = signals[key]
        try:
            flags, friction = gates(r, decided, json.loads(terms))
            contract(r)
            waterfall(r)
            x = r["x"]
            if (not all(map(e.finite,(x["trigger_net"], x["exit_drift"])))
                    or abs(x["trigger_net"]-r["net"]-x["exit_drift"]) > .005):
                raise ValueError("exit drift mismatch")
        except (ValueError, KeyError, TypeError, OverflowError):
            issues["invalid_evidence"] += 1
            continue
        verified.append(dict(r, flags=flags, friction=friction))
    issues["entered_without_valid_close"] = states["entered"]-len(keys)
    def by(field):
        return {k:compare([r for r in verified if r[field]==k]) for k in sorted({r[field] for r in verified})}
    return dict(signals=states, issues=issues, rules=compare(verified), by_day=by("day"), by_style=by("style"))


def run(root,start,end):
    if not start <= end < datetime.now(e.ET).date() or end > date(2026,12,29):
        raise ValueError("Use completed authorized history only")
    out = {}
    for name, arms in ((e.FILE, ("QQQ",)), (e.STUDY,e.ARMS)):
        portfolios, coverage = e.load(root,name,arms,start,end)
        with closing(e.read(root/name)) as db:
            for arm in arms:
                signals = {(d,s,t):(state,at,x) for d,s,t,state,at,x in db.execute(
                    "SELECT day,style,slot,state,decided,terms FROM signals "
                    "WHERE symbol=? AND day BETWEEN ? AND ?",(arm,str(start),str(end)))}
                out[arm] = dict(coverage=coverage[arm], **audit(portfolios[arm],signals))
    return out


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]),date.fromisoformat(sys.argv[2]),
                         date.fromisoformat(sys.argv[3])),indent=2,allow_nan=False))
