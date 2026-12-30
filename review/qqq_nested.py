"""Offline QQQ entry-filter audit. No model calls, policy export or order path."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
from fractions import Fraction
import json
from pathlib import Path
import sys

from app.market_calendar import MarketCalendar, get_market_session
from review import qqq_edge as edge
from review.qqq_delay import receipt

CUTOFF = date(2026, 12, 29)
RULES = ("all", "positive_ev", "cost_buffer", "prior_net", "prior_and_buffer")
TRAIN, STEP = 20, 5


def observation(row, decided, signal):
    """Whitelist decision fields separately from outcomes, using integer cents."""
    receipt(row, decided, signal)
    session = get_market_session(MarketCalendar.NYSE, date.fromisoformat(row["day"]))
    if not session or not session.market_open.timestamp() <= decided < session.market_close.timestamp()-1200:
        raise ValueError("entry window")
    if not all(edge.finite(signal[k]) for k in ("ev", "cost", "target", "oldest")):
        raise ValueError("nonfinite decision")
    if not (0 <= decided-signal["oldest"] <= 15 and signal["cost"] >= 0 and signal["target"] > 0):
        raise ValueError("invalid decision")
    legs = len(signal["legs"])
    return dict(style=row["style"], ev=round(signal["ev"]*100),
                buffer=round(signal["target"]*100)-round(signal["cost"]*100)-200*legs,
                net=round(row["net"]*100), sides=2*legs)


def select(rows, rule, prior):
    if rule not in RULES and rule != "cash":
        raise ValueError("unknown rule")
    kept = []
    for r in rows:
        if rule == "cash" or (rule == "positive_ev" and r["ev"] <= 0):
            continue
        if rule in ("prior_net", "prior_and_buffer") and r["style"] not in prior:
            continue
        if rule in ("cost_buffer", "prior_and_buffer") and r["buffer"] <= 0:
            continue
        kept.append(r)
    return kept


def money(rows, extra=0):
    # 1 cent per share per leg per side costs $1 on a standard contract.
    return sum(r["net"]-100*extra*r["sides"] for r in rows)


def fit(days):
    sample = defaultdict(list)
    seen = Counter()
    for rows in days:
        seen.update({r["style"] for r in rows})
        for r in rows:
            sample[r["style"]].append(r)
    return {k for k,v in sample.items() if len(v)>=20 and seen[k]>=10 and money(v,1)>0}


def choose(train):
    """Two chronological inner validation blocks. Never optimize on outer returns."""
    if len(train) != TRAIN:
        raise ValueError("incomplete training window")
    best, score = "cash", 0
    for rule in RULES:
        gains = []
        for cut in (10, 15):
            prior = fit(train[:cut])
            test = [r for day in train[cut:cut+STEP] for r in day]
            picks = select(test, rule, prior)
            gains.append(money(picks,1))
        if min(gains)>0 and sum(gains)>score:
            best, score = rule, sum(gains)
    return best


def drawdown(pnl):
    equity = peak = worst = 0
    for value in pnl:
        equity += value
        peak = max(peak, equity)
        worst = max(worst, peak-equity)
    return worst/100


def thinning(pairs):
    """Exact expectation of sampling without replacement within day and leg count."""
    expected = Fraction(0)
    selected = 0
    for available, kept in pairs:
        sizes = Counter(r["sides"] for r in kept)
        for sides, count in sizes.items():
            group = [r for r in available if r["sides"] == sides]
            if count > len(group):
                raise ValueError("unmatched selection")
            expected += Fraction(money(group)*count, len(group))
        selected += money(kept)
    if not any(kept for _, kept in pairs):
        return None
    baseline = sum(money(a) for a,_ in pairs)
    return dict(expected_net=float(round(expected/100,2)),
                activity_effect=float(round((expected-baseline)/100,2)),
                selection_effect=float(round((selected-expected)/100,2)))


def summarize(pairs):
    if not pairs:
        return None
    kept = [r for _, rows in pairs for r in rows]
    all_rows = [r for rows,_ in pairs for r in rows]
    changes = [(money(k)-money(a))/100 for a,k in pairs]
    stress = {str(n):dict(net=money(kept,n)/100, control=money(all_rows,n)/100,
                          delta=(money(kept,n)-money(all_rows,n))/100) for n in (0,1,2,5)}
    sides = sum(r["sides"] for r in kept)
    return dict(same_count=thinning(pairs), sessions=len(pairs), available=len(all_rows), retained=len(kept),
                cash_days=sum(not k for _,k in pairs), stress=stress,
                pnl_per_entry=round(money(kept)/100/len(kept),2) if kept else None,
                cost_headroom_cents=round(money(kept)/100/sides,3) if sides else None,
                daily_drawdown=drawdown(money(k) for _,k in pairs),
                control_drawdown=drawdown(money(a) for a,_ in pairs),
                avoided_losses=(sum(min(r["net"],0) for r in kept)-
                                sum(min(r["net"],0) for r in all_rows))/100,
                missed_profits=(sum(max(r["net"],0) for r in all_rows)-
                                sum(max(r["net"],0) for r in kept))/100,
                worst_daily_delta=min(changes), mean_delta_interval=edge.interval(changes))


def walk(calendar, samples):
    """Use consecutive exchange dates. Never bridge gaps or score partial test blocks."""
    folds, paired = [], []
    for start in range(TRAIN, len(calendar)-STEP+1, STEP):
        history, future = calendar[start-TRAIN:start], calendar[start:start+STEP]
        fold = dict(first=future[0], last=future[-1])
        folds.append(fold)
        if any(not samples.get(day) for day in history):
            fold["status"] = "training gap"
            continue
        train = [samples[day] for day in history]
        rule = choose(train)
        fold["rule"] = rule
        if any(not samples.get(day) for day in future):
            fold["status"] = "test gap"
            continue
        prior = fit(train)
        block = [(samples[d],select(samples[d],rule,prior)) for d in future]
        paired.extend(block)
        fold.update(status="scored", results=summarize(block))
    streak = 0
    for day in reversed(calendar):
        if not samples.get(day):
            break
        streak += 1
    needed = max(0, TRAIN+STEP-streak)
    needed += (-(len(calendar)+needed-TRAIN)) % STEP
    return dict(matched_days=sum(bool(samples.get(d)) for d in calendar),
                trailing_days=streak, minimum_more_for_first_block=needed if not paired else 0, folds=folds, out_of_sample=summarize(paired))


def collect(root, file, arm, days):
    groups, coverage = edge.load(root,file,(arm,),days[0],days[-1])
    if groups is None:
        return {"status":"missing ledger"}
    with closing(edge.read(root/file)) as db:
        rows = db.execute("""SELECT day, style, slot, state, decided, terms FROM signals
            WHERE symbol=? AND day BETWEEN ? AND ?""",(arm,days[0],days[-1])).fetchall()
        incomplete = db.execute("""SELECT DISTINCT day FROM trials WHERE symbol=? AND day BETWEEN ? AND ?
            AND (reason IS NULL OR reason='' OR reason='unresolved' OR closed IS NULL)""",
            (arm,days[0],days[-1])).fetchall()
    invalid = {d for d, in incomplete}
    entries = {}
    for d,style,slot,state,at,terms in rows:
        if state=="pending":
            invalid.add(d)
        if state=="entered":
            entries[d,style,slot] = at,terms
    sample = defaultdict(list)
    for row in groups[arm]:
        d = row["day"]
        try:
            at,terms = entries.pop((d,row["style"],row["slot"]))
            sample[d].append(observation(row,at,json.loads(terms)))
        except (KeyError, TypeError, ValueError, OverflowError, ArithmeticError):
            invalid.add(d)
    invalid.update(k[0] for k in entries)
    for d in invalid:
        sample.pop(d,None)
    if coverage[arm].get("invalid"):
        return dict(status="invalid ledger rows", coverage=coverage[arm])
    by_style = defaultdict(list)
    for day in days:
        for r in sample.get(day,[]):
            by_style[r["style"]].append(r)
    descriptive = {rule:summarize([(sample[d],select(sample[d],rule,set()))
                                    for d in days if sample.get(d)]) for rule in RULES[:3]}
    return dict(coverage=coverage[arm], excluded_dates=len(invalid),
                descriptive_only=descriptive,
                observed_by_style={style:dict(n=len(group),net=money(group)/100,
                                               stressed=money(group,1)/100)
                                   for style,group in sorted(by_style.items())},
                **walk(days,sample))


def run(root, start, end):
    if not start <= end <= CUTOFF or end>=datetime.now(edge.ET).date() or (end-start).days>366:
        raise ValueError("completed approved QQQ window required")
    days = [str(d) for i in range((end-start).days+1)
            if get_market_session(MarketCalendar.NYSE,d:=start+timedelta(days=i))]
    if not days:
        raise ValueError("no sessions")
    return {arm:collect(root,file,arm,days)
            for file,arms in ((edge.FILE,("QQQ",)),(edge.STUDY,edge.ARMS)) for arm in arms}


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1]),date.fromisoformat(sys.argv[2]),
                         date.fromisoformat(sys.argv[3])), allow_nan=False))
