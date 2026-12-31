"""Bounded, read-only projection of closed QQQ managed-edge reports."""
from datetime import timedelta
from functools import lru_cache
import json
from math import isfinite

from app.market_calendar import MarketCalendar, get_market_session

MODELS = ("managed", "passage", "friction", "smile", "veto", "stopping",
          "exposure", "bayes", "tail", "joint")


def count(x, limit=100000):
    if type(x) is not int or not 0 <= x <= limit:
        raise ValueError
    return x


def number(x):
    if type(x) not in (int, float) or not isfinite(x) or abs(x)>1e10:
        raise ValueError
    return x


def observation(item, matched):
    n = count(item["n"])
    rejected = count(item["rejected"], n) if matched else None
    if not n:
        if item["delta"] is not None:
            raise ValueError
        return None
    a,b,d = (number(item[k]) for k in ("original","alternative","delta"))
    if round(b-a,2) != d:
        raise ValueError
    return dict(n=n, baseline=a, alternative=b, delta=d, rejected=rejected)


@lru_cache(maxsize=1536)
def read(path, stamp, arm, day, close):
    with path.open("rb") as src:
        raw = src.read(4_000_001)
    if len(raw)>4_000_000:
        raise ValueError
    doc = json.loads(raw)
    if (doc["day"]!=day or doc["mode"]!="shadow" or doc["version"]!=1
            or doc["promotion"] is not False or doc["closed"] is not True
            or number(doc["at"])<close):
        raise ValueError
    ledger = doc["portfolios"][arm]
    if count(doc["invalid"][arm]) or count(ledger["gaps"].get("unsettled",0)):
        raise ValueError
    results = {}
    for name in MODELS:
        all_pairs = observation(ledger["matched"][name], True)
        early = observation(ledger["prospective"][name], False)
        if early and (not all_pairs or early["n"]>all_pairs["n"]):
            raise ValueError
        if early and early["n"]==all_pairs["n"] and early["delta"]!=all_pairs["delta"]:
            raise ValueError
        score = doc["validation"][arm][name]
        p = score.get("p_adjusted")
        if (score["required"]!=80 or type(score["review"]) is not bool
                or (p is not None and not 0<=number(p)<=1)):
            raise ValueError
        results[name] = dict(matched=all_pairs, forward=early,
                             validation=(count(score["days"],80), count(score["missing_sessions"],160),
                                         None if score["net_delta"] is None else number(score["net_delta"]),
                                         score["review"],p))
    return doc["at"], results


def progress(days, key):
    valid = []
    gaps = 0
    for _, data in days[:160]:
        if len(valid)==80:
            break
        if data is None:
            gaps += 1
        elif data[key]["forward"]:
            valid.append(data[key]["forward"])
    n = len(valid)
    delta = round(sum(r["delta"] for r in valid),2) if valid else None
    status = "Collecting"
    p = None
    if gaps:
        status = "Evidence gap"
    elif n+max(0,160-len(days))<80:
        status = "Insufficient sessions"
    elif days:
        last = days[min(len(days),160)-1][1]
        check = last[key]["validation"] if last else None
        if not check or check[:3] != (n,0,delta):
            status = "Verify totals"
        elif n == 80:
            p = check[4]
            stages = (valid[:20],valid[20:30],valid[30:])
            positive = all(round(sum(r["delta"] for r in g),2)>0 and
                           round(sum(r["alternative"] for r in g),2)>0 for g in stages)
            if p is None or check[3] != (positive and p < .05):
                status = "Verify totals"
            else:
                status = "Review only" if check[3] else "Test failed"
    return dict(eligible=n, remaining=80-n, gaps=gaps, status=status, adjusted=p,
                validation_delta=delta)


def totals(rows, key, lane):
    selected = [item[key][lane] for _,item in rows if item and item[key][lane]]
    def total(field):
        return round(sum(v[field] for v in selected),2) if selected else None
    return dict(days=len(selected), n=sum(v["n"] for v in selected),
                baseline=total("baseline"),alternative=total("alternative"),delta=total("delta"),
                rejected=total("rejected") if lane=="matched" and key!="stopping" else None)


def load(folder, arm, period, now, calendar, first):
    # Preserve the original validation window when the display archive rolls over.
    dates = list(reversed(calendar))
    if dates and dates[0][0] > str(first):
        anchor = []
        day = first
        while day < now.date() and len(anchor)<160:
            session = get_market_session(MarketCalendar.NYSE,day)
            if session:
                anchor.append((str(day),session.market_close.timestamp()))
            day += timedelta(days=1)
        dates = sorted(set(anchor+dates))
    history = []
    for day, close in dates:
        path = folder/f"managed-edge-{day}.json"
        try:
            at, data = read(path,path.stat().st_mtime_ns,arm,day,close)
            if at > now.timestamp():
                raise ValueError
        except (OSError, ValueError, TypeError, KeyError, ArithmeticError, RecursionError, AttributeError):
            data = None
        history.append((day,data))
    window = history[-period:]
    return dict(scheduled=min(160,len(history)), available=sum(v is not None for _,v in window),
                sessions=len(window), rows=[
                    dict(key=k, matched=totals(window,k,"matched"), forward=totals(window,k,"forward"),
                         **progress(history,k)) for k in MODELS])
