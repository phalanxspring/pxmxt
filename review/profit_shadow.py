"""Read-only daily stopping experiments. All monetary output is integer cents."""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from statistics import mean, stdev
from math import sqrt

TARGETS = (50, 100, 150, 250, 350, 500)
FLOORS = ((10000, 5000), (20000, 14000), (30000, 24000), (40000, 34000))
FIRST = "2026-12-31"


def cents(value):
    return int((Decimal(str(value))*100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def threshold(frame):
    if not frame:
        return None
    if (frame.get("reversal") or 0) > .40:
        return 10000
    if frame["regime"].endswith("elevated"):
        return 25000
    return 35000 if frame["regime"].startswith("range") else 50000


def continuation(history):
    """One observation per previous session reaching $100, including zero further entries."""
    samples = [-p["fixed_100"]["delta"] for p in history
               if p["fixed_100"]["stop"] is not None and p["fixed_100"]["delta"] is not None]
    bound = mean(samples)-2*stdev(samples)/sqrt(len(samples)) if len(samples)>=20 else None
    return dict(sessions=len(samples), mean=round(mean(samples)) if samples else None,
                lower=round(bound, 2) if bound is not None else None,
                stop=bound is not None and bound<=0)


def replay(rows, frames, history=()):
    """A locked arm keeps every already admitted position, including same-time entries."""
    events = defaultdict(list)
    for r in rows:
        if r["closed"] is not None:
            if r["closed"] <= r["entered"] or r["net"] is None:
                raise ValueError("invalid close")
            events[r["closed"]].append(cents(r["net"]))
    policies = {"baseline": None, **{f"fixed_{x}":x*100 for x in TARGETS},
                "trailing":50000, "regime":None, "first_risk":None, "continuation":50000}
    prior = continuation(history)
    if rows:
        policies["first_risk"] = cents(min(rows,key=lambda r:r["entered"])["risk"])
    result = {}
    for name, target in policies.items():
        peak = balance = missing = 0
        stop = None
        for t, values in sorted(events.items()):
            balance += sum(values)
            peak = max(peak, balance)
            if name == "regime":
                target = threshold(frames.get(int(t//300)*300))
                missing += target is None
            if ((target is not None and balance>=target) or
                (name=="trailing" and any(peak>=high and balance<=low for high,low in FLOORS)) or
                (name=="continuation" and balance>=10000 and prior["stop"])):
                stop = t
                break
        kept = [r for r in rows if stop is None or r["entered"]<=stop]
        realized = high = 0
        for t in sorted(events):
            realized += sum(cents(r["net"]) for r in kept if r["closed"]==t)
            high = max(high, realized)
        closed = [r for r in kept if r["closed"] is not None]
        result[name] = dict(stop=stop, target=target, peak=high, net=realized,
                            giveback=high-realized, avoided=len(rows)-len(kept),
                            closed=len(closed), pending_exit=len(kept)-len(closed),
                            wins=sum(cents(r["net"])>0 for r in closed), missing_frames=missing)
    base = result["baseline"]
    for p in result.values():
        p["delta"] = None if base["pending_exit"] else p["net"]-base["net"]
    result["continuation"]["evidence"] = prior
    return result


def study(day, now, closed, groups, frames, previous):
    from review.shadow_engine import ARMS
    if set(groups)!=set(ARMS):
        raise ValueError("incomplete portfolios")
    prior = {p["day"]:p for p in previous if FIRST<=p["day"]<day and p["closed"]}
    portfolios = {}
    for arm in ARMS:
        history = [p["portfolios"][arm] for p in prior.values()]
        outcomes = replay(groups[arm],frames,history)
        for name, outcome in outcomes.items():
            diffs = [p[name]["delta"] for p in history if p[name]["delta"] is not None
                     and p[name]["avoided"] and not p[name]["missing_frames"]]
            outcome["prior_changed_days"] = len(diffs)
            outcome["prior_delta"] = sum(diffs)
            outcome["review_ready"] = len(diffs)>=20 and mean(diffs)>2*stdev(diffs)/sqrt(len(diffs))
        portfolios[arm] = outcomes
    return dict(version=1,day=day,at=now,closed=closed,unit="USD cents",
                sample="forward" if day>=FIRST else "historical",portfolios=portfolios)


def update(engine, folder, session, now, report):
    import json
    from review.shadow_engine import ARMS, save
    day = str(session.session_date)
    if set(report["portfolios"])!=set(ARMS) or any(p["invalid"] for p in report["portfolios"].values()):
        raise ValueError("invalid receipts")
    path = folder/f"regime-{day}.json"
    frames = {}
    if path.exists():
        data = json.loads(path.read_text())
        if data["day"]!=day or data["at"]>now:
            raise ValueError("invalid frame clock")
        frames = {int(k):v for k,v in data["frames"].items()}
    paths = sorted(p for p in folder.glob("profit-????-??-??.json") if p.name<f"profit-{day}.json")
    prior = [json.loads(p.read_text()) for p in paths[-60:]]
    output = study(day,now,report["phase"]=="closed",engine.trials,frames,prior)
    save(folder,f"profit-{day}.json",output)
