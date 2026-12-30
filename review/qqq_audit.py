"""Retrospective QQQ research on completed dates. No runtime integration."""
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
import json
import sys

import numpy as np

from app.analytics.session_paper import impact
from app.market_calendar import MarketCalendar, get_market_session
from app.services.execution_evidence import cross
from app.services.managed_study import observations
from review import qqq_edge as e
from review.qqq_scenarios import contract, close_time


def price(legs, books, opening, after, until):
    for name, _ in legs:
        t, bid, ask, size = books[name]
        if not all(map(e.finite, (t, bid, ask, size))) or size < 1 or t > until:
            raise ValueError
    cash = cross(legs, books, opening, after)
    if cash is None:
        raise ValueError
    drag = fees = slip = 0
    for name, _ in legs:
        _, b, a, size = books[name]
        drag += 50 * (a-b)
        fees += .65
        slip += impact(b, a, size)
    return cash, drag, fees, slip


def waterfall(r):
    x = r["x"]
    op = price(x["legs"], x["entry_books"], True, r["slot"]*300-15, r["entered"])
    cl = price(x["legs"], x["exit_books"], False, r["entered"], r["closed"])
    cash, drag, fees, slip = map(sum, zip(op, cl))
    if any(not e.finite(v) or abs(v-u) > .0051 for v, u in (
            (x["cash"], op[0]), (x["opening_cost"], sum(op[2:])),
            (r["cost"], fees+slip), (r["net"], cash-fees-slip))):
        raise ValueError
    return dict(midpoint=cash+drag, crossing=drag, fees=fees, impact=slip, net=r["net"])


def paired(events, arm):
    totals = Counter()
    for event in events:
        states = event["states"]
        if not all(states.get(k) == "skip" or
                   (states.get(k) == "closed" and e.finite(event["net"].get(k))) for k in e.ARMS):
            totals["excluded"] += 1
            continue
        def pnl(k):
            return 0 if states[k] == "skip" else event["net"][k]
        delta = pnl(arm)-pnl("control")
        totals["matched"] += 1
        totals["delta"] += delta
        if states[arm] == "skip":
            totals["avoided_loss" if delta > 0 else "forgone_profit"] += abs(delta)
        else:
            totals["participation_delta"] += delta
    return {k:round(v, 2) for k,v in totals.items()}


def grid(day, raw):
    s = get_market_session(MarketCalendar.NYSE, date.fromisoformat(day))
    if not s:
        raise ValueError
    bars = np.asarray(raw, dtype=float)
    expected = np.arange(s.market_open.timestamp(), s.market_close.timestamp(), 300)
    if (bars.shape != (len(expected), 6) or not np.array_equal(bars[:,0], expected)
            or not np.isfinite(bars).all() or np.any(bars[:,1:5] <= 0)
            or np.any(bars[:,2] < bars[:,[1,4]].max(axis=1))
            or np.any(bars[:,3] > bars[:,[1,4]].min(axis=1))):
        raise ValueError
    return bars


def prefix(b, n):
    p = b[:n]
    return [p[-1,4]/p[0,1]-1, p[-1,4]/p[-3,1]-1, p[:,2].max()/p[:,3].min()-1]


def analogs(history, day, slot):
    today = history[day]
    n = int((slot*300-today[0,0])/300)
    if not 3 <= n < len(today):
        raise ValueError
    past = [history[d] for d in sorted(history) if d < day and len(history[d]) == len(today)]
    if len(past) < 20:
        raise ValueError
    X = np.asarray([prefix(b,n) for b in past])
    distance = np.linalg.norm((X-prefix(today,n))/X.std(axis=0).clip(min=1e-6), axis=1)
    nearest = [past[i] for i in np.argsort(distance, kind="stable")[:20]]
    return np.asarray([b[-1,4]/b[n-1,4] for b in nearest])*today[n-1,4]


def replay(r, rows, book):
    x = r["x"]
    end = min([close_time(r["day"])-900, r["closed"]+900] +
              [v["entered"] for v in rows if v["style"] == r["style"]
               and v["day"] == r["day"] and v["entered"] >= r["closed"] and v is not r])
    # Use only entire post-exit sample slots, never carry a quote forward.
    for slot in range(int(r["closed"]//300)+1, int(end//300)):
        try:
            cash, _, fee, slip = price(x["legs"], book(slot), False, r["closed"], (slot+1)*300)
        except (KeyError, ValueError, TypeError):
            continue
        return round(x["cash"]+cash-x["opening_cost"]-fee-slip, 2)


def analyze(rows, history, book):
    sums, counts = Counter(), Counter()
    errors = []
    for r in rows:
        try:
            legs = contract(r)["legs"]
            sums.update(waterfall(r))
        except (KeyError, ValueError, TypeError):
            counts["unverified"] += 1
            continue
        counts["verified"] += 1
        if r["reason"] == "protective stop":
            counts["stops"] += 1
            mark = replay(r, rows, book)
            if mark is not None:
                counts["later_marks"] += 1
                counts["recovered_to_flat_or_better"] += int(mark >= 0)
                sums["later_mark_delta"] += mark-r["net"]
        try:
            band = analogs(history, r["day"], r["slot"])
        except (KeyError, ValueError):
            continue
        close = history[r["day"]][-1,4]
        errors.append(abs(float(np.median(band))-close))
        counts["within_10_90_band"] += int(np.quantile(band,.1) <= close <= np.quantile(band,.9))
        for shock in (-.02, -.01, 0, .01, .02):
            spot = r["x"]["spot"]*(1+shock)
            payoff = sum(q["units"]*max(0, (spot-q["strike"])*(1 if q["kind"]=="call" else -1))
                         for q in legs)
            sums[f"expiry_scenario_{shock:+.0%}"] += payoff+r["x"]["cash"]-2*r["x"]["opening_cost"]
    return dict(counts=counts, dollars={k:round(v,2) for k,v in sums.items()},
                analog_trades=len(errors), median_absolute_error=float(np.median(errors)) if errors else None)


def study(root, start, end):
    if not start <= end < datetime.now(e.ET).date() or end > date(2026,12,29):
        raise ValueError("Outside completed study period")
    history = {}
    rejected = 0
    with closing(e.read(root/"historical-qqq-v1.sqlite")) as db:
        for day, bars in db.execute("SELECT day,bars FROM sessions WHERE symbol='QQQ' AND day BETWEEN ? AND ?",
                                    (str(end-timedelta(days=274)), str(end))):
            try:
                history[day] = grid(day, json.loads(bars))
            except (TypeError, ValueError):
                rejected += 1
    with closing(e.read(root/e.STUDY)) as db:
        events = observations(db,start,end)
    report = dict(start=str(start), end=str(end), valid_sessions=len(history), rejected=rejected,
                  vs_control={a:paired(events,a) for a in e.ARMS if a!="control"}, portfolios={})
    with closing(e.read(root/"samples.sqlite")) as db:
        @lru_cache(maxsize=100)
        def book(slot):
            return e.flow_pairs.observed(db,slot)
        for name, arms in ((e.FILE, ("QQQ",)), (e.STUDY, e.ARMS)):
            groups, coverage = e.load(root,name,arms,start,end)
            for arm, rows in groups.items():
                report["portfolios"][arm] = dict(coverage=coverage[arm], **analyze(rows,history,book))
    return report


if __name__ == "__main__":
    print(json.dumps(study(Path(sys.argv[1]), date.fromisoformat(sys.argv[2]),
                           date.fromisoformat(sys.argv[3])), indent=2, allow_nan=False))
