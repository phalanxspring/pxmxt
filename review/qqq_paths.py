"""Completed-session QQQ cost, path and risk diagnostics. No runtime imports this module."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
from functools import lru_cache
import json
from pathlib import Path
import sys

import numpy as np

from review import qqq_edge as edge
from review.qqq_audit import grid, prefix, price, paired
from review.qqq_delay import receipt
from review.qqq_gates import gates
from app.services.managed_study import observations


def classify(history, day, slot):
    """Range versus comparable prior prefixes, known before the decision slot."""
    bars = history.get(day)
    if bars is None:
        return "unknown"
    n = int((slot*300-bars[0,0])/300)
    if not 3 <= n < len(bars):
        return "unknown"
    prior = [prefix(b,n)[2] for d,b in sorted(history.items())
             if d<day and len(b)==len(bars)][-60:]
    if len(prior)<20:
        return "unknown"
    change, momentum, width = prefix(bars,n)
    if width < np.quantile(prior,.8):
        return "ordinary"
    return "wide reversal" if change*momentum<0 else "wide directional"


def entry(r, decided, signal):
    flags, cost = gates(r,decided,signal)
    x = r["x"]
    # Reserve one additional cent on each side of every contract.
    total = round(cost + 2*r["legs"],2)
    return dict(all=True, half_target=flags["half_target"],
                buffered=flags["depth_two"] and total < x["stop"] and total <= x["target"]/2)


def path(r, lookup):
    """In-position only. Mark decision and exit must use different snapshots."""
    x = r["x"]
    points = []
    for slot in range(int(r["entered"]//300)+1, int(x["trigger"]//300)+1):
        at, quotes = lookup(slot)
        if at is None or not r["entered"] < at < x["trigger"]:
            continue
        try:
            after = points[-1][1] if points else r["entered"]
            cash,_,fees,slip = price(x["legs"],quotes,False,after,at)
        except (KeyError,ValueError,TypeError):
            continue
        points.append((slot,at,round(x["cash"]-x["opening_cost"]+cash-fees-slip,2)))
    return points


def exit_tests(r, points):
    """Stop at first trigger per rule. A gap never substitutes a later price."""
    x = r["x"]
    peak = 0
    out = {}
    for i,(slot,at,net) in enumerate(points):
        peak = max(peak,net)
        for rule,hit in (("take_half",net>=x["target"]/2),
                         ("trail_half",peak>=x["target"]/2 and net<=peak/2),
                         ("cut_half",net<=-x["stop"]/2)):
            if not hit or rule in out:
                continue
            out[rule] = None
            if i+1<len(points):
                next_slot,when,value = points[i+1]
                if next_slot==slot+1 and at<when<x["trigger"]:
                    out[rule] = value
    return out


def exits(rows):
    stats = {}
    seen = [r for r in rows if r["points"]]
    for rule in ("take_half","trail_half","cut_half"):
        hits = [r for r in rows if rule in r["tests"]]
        matched = [r for r in hits if r["tests"][rule] is not None]
        stats[rule] = dict(triggers=len(hits), comparable=len(matched),
                           missing=len(hits)-len(matched))
        if matched:
            base = sum(r["net"] for r in matched)
            alt = sum(r["tests"][rule] for r in matched)
            stats[rule].update(recorded=round(base,2),alternative=round(alt,2),
                               delta=round(alt-base,2))
    peaks = [max(p[2] for p in r["points"]) for r in seen]
    lows = [min(p[2] for p in r["points"]) for r in seen]
    return dict(sampled=len(seen), no_mark=len(rows)-len(seen),
                observed_green_then_loss=sum(v>0 and r["net"]<0 for v,r in zip(peaks,seen)),
                median_best=float(np.median(peaks)) if seen else None,
                median_worst=float(np.median(lows)) if seen else None, rules=stats)


def policy(rows, key):
    kept = [r for r in rows if r["rules"][key]]
    daily = {d:0 for d in sorted({r["day"] for r in rows})}
    events = []
    for r in kept:
        daily[r["day"]] += r["net"]-2*r["legs"]
        events.extend([(r["entered"],1,r["risk"]),(r["closed"],0,-r["risk"])])
    risk = peak = 0
    for _,_,diff in sorted(events):
        risk += diff
        peak = max(peak,risk)
    result = dict(fills=len(kept),excluded=len(rows)-len(kept),
                  net=None, stressed=None, peak_risk=None, stressed_daily_interval=None)
    if kept:
        result.update(net=round(sum(r["net"] for r in kept),2),
                      stressed=round(sum(daily.values()),2), peak_risk=round(peak,2),
                      stressed_daily={k:round(v,2) for k,v in daily.items()},
                      stressed_daily_interval=edge.interval(list(daily.values())))
    return result


def portfolio(rows, signals, regime, lookup):
    valid = []
    for r in rows:
        try:
            decided,terms = signals[r["day"],r["style"],r["slot"]]
            signal = json.loads(terms)
            rules = entry(r,decided,signal)
            receipt(r,decided,signal)
        except (ValueError,TypeError,KeyError,OverflowError):
            continue
        points = path(r,lookup)
        valid.append(dict(r,rules=rules,regime=regime(r["day"],r["slot"]),
                          points=points,tests=exit_tests(r,points)))
    def compare(group):
        return {k:policy(group,k) for k in ("all","half_target","buffered")}
    def breakdown(field):
        return {k:compare([r for r in valid if r[field]==k]) for k in sorted({r[field] for r in valid})}
    return dict(invalid=len(rows)-len(valid),entries=compare(valid),exits=exits(valid),
                by_regime=breakdown("regime"),by_style=breakdown("style"))


def run(root,start,end):
    if not start<=end<datetime.now(edge.ET).date() or end>date(2026,12,29):
        raise ValueError("Outside approved completed history")
    history = {}
    errors = Counter()
    with closing(edge.read(root/"historical-qqq-v1.sqlite")) as db:
        for day,raw in db.execute("SELECT day,bars FROM sessions WHERE symbol='QQQ' AND day BETWEEN ? AND ?",
                                  (str(end-timedelta(days=274)),str(end))):
            try:
                history[day] = grid(day,json.loads(raw))
            except (ValueError,TypeError):
                errors["invalid_grid"] += 1
    @lru_cache(maxsize=512)
    def regime(day,slot):
        return classify(history,day,slot)
    out = dict(start=str(start),end=str(end),grids=len(history),errors=errors,portfolios={})
    flow = edge.flow_pairs
    with closing(edge.read(root/"samples.sqlite")) as source:
        @lru_cache(maxsize=128)
        def lookup(slot):
            data = flow.ai.read_sample(source,slot)
            if not data:
                return None,{}
            at,chain,_ = flow.history_options.parse(data)
            if int(at.timestamp())//300!=slot:
                errors["misdated"] += 1
                return None,{}
            book = flow.book(at,chain)
            sizes = {q.contract.contract_symbol:min(q.bid_size or 0,q.ask_size or 0)
                     for q in chain.contracts}
            return at.timestamp(),{n:(*v,sizes[n]) for n,v in book.items()}
        for name,arms in ((edge.FILE,("QQQ",)),(edge.STUDY,edge.ARMS)):
            groups,coverage = edge.load(root,name,arms,start,end)
            with closing(edge.read(root/name)) as db:
                for arm in arms:
                    signals = {(d,s,t):(at,x) for d,s,t,at,x in db.execute(
                        "SELECT day,style,slot,decided,terms FROM signals "
                        "WHERE symbol=? AND day BETWEEN ? AND ? AND state='entered'",
                        (arm,str(start),str(end)))}
                    out["portfolios"][arm] = dict(coverage=coverage[arm],
                        **portfolio(groups[arm],signals,regime,lookup))
                if name==edge.STUDY:
                    buckets = defaultdict(list)
                    for event in observations(db,start,end):
                        buckets[regime(event["day"],event["slot"])].append(event)
                    out["vs_control"] = {k:{a:paired(v,a) for a in edge.ARMS if a!="control"}
                                         for k,v in buckets.items()}
    return out

def render(result):
    def money(v):
        return "—" if v is None else f"{v:,.2f}"
    lines = [f'# QQQ paper replay · {result["start"]} to {result["end"]}', '',
             'Dollar amounts are simulated. Stress adds one cent per leg on each crossing.',
             'Blank estimates have no comparable outcomes. Portfolio results overlap.', '']
    for arm,item in result["portfolios"].items():
        lines.extend([f'## {arm}', '', '| Entry rule | Fills | Net | Stressed | Peak modeled risk |',
                      '|---|---:|---:|---:|---:|'])
        for key,row in item["entries"].items():
            lines.append(f'| {key} | {row["fills"]} | {money(row["net"])} | '
                         f'{money(row["stressed"])} | {money(row["peak_risk"])} |')
        x = item["exits"]
        lines.extend(['',f'{x["sampled"]} fills had an intermediate mark. {x["no_mark"]} had none. '
                      f'{x["observed_green_then_loss"]} had a positive mark before closing at a loss.',
                      '', '| Exit rule | Triggers | Comparable | Recorded | Alternative | Change |',
                      '|---|---:|---:|---:|---:|---:|'])
        for key,r in x["rules"].items():
            lines.append(f'| {key} | {r["triggers"]} | {r["comparable"]} | '
                         f'{money(r.get("recorded"))} | {money(r.get("alternative"))} | {money(r.get("delta"))} |')
        lines.append('')
    lines.extend(['## Matched managed decisions against control', '',
                  '| Range group | Arm | Matches | Excluded | Net change |','|---|---|---:|---:|---:|'])
    for group,arms in result["vs_control"].items():
        for arm,v in arms.items():
            lines.append(f'| {group} | {arm} | {v.get("matched",0)} | {v.get("excluded",0)} | {money(v.get("delta"))} |')
    lines.extend(['','These exploratory comparisons hold other fills fixed. Sparse five-minute marks '
                  'cannot establish executable prices or true intratrade extremes.'])
    return "\n".join(lines)


if __name__=="__main__":
    result = run(Path(sys.argv[1]),date.fromisoformat(sys.argv[2]),date.fromisoformat(sys.argv[3]))
    print(render(result) if sys.argv[4:]==["--report"] else json.dumps(result,allow_nan=False,indent=2))
