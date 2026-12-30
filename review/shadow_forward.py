"""Fixed-date offline replication study. No selection, policy export or broker calls."""
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from itertools import product
import json

from app.market_calendar import MarketCalendar, get_market_session
from app.services import shadow_dashboard as ui

ANCHOR = date(2026, 12, 30)
STAGES = (("initial", 20), ("replication", 10), ("test", 50))


@lru_cache(maxsize=1)
def calendar():
    sessions = []
    for offset in range(180):
        day = ANCHOR + timedelta(days=offset)
        session = get_market_session(MarketCalendar.NYSE, day)
        if session:
            sessions.append((str(day), session.market_close + timedelta(minutes=1)))
        if len(sessions) == sum(n for _, n in STAGES):
            return tuple(sessions)
    raise ValueError("insufficient calendar")


def sign_flip(values):
    """One-sided randomization under independent, sign-symmetric five-day blocks."""
    if len(values) != 50:
        raise ValueError("fixed test window required")
    totals = [sum(values[i:i+5]) for i in range(0, 50, 5)]
    observed = sum(totals)
    upper = sum(sum(s*x for s, x in zip(signs, totals)) >= observed
                for signs in product((-1, 1), repeat=10))
    return upper/1024


def holm(raw):
    if set(raw) != set(ui.KEYS):
        raise ValueError("fixed comparison family required")
    adjusted = {}
    largest = 0
    for i, key in enumerate(sorted(raw, key=raw.get)):
        largest = max(largest, raw[key]*(len(raw)-i))
        adjusted[key] = min(1, largest)
    return adjusted


def period(rows, vol, final):
    valid = [row for row in rows if row and "n" in row]
    if len(valid) < len(rows):
        return dict(missing=len(rows)-len(valid), passed=False)
    # Integer cents and 0.0001 bp avoid spurious tie-breaking in permutation tests.
    unit = 10000 if vol else 100
    change = [round((r["alternative"]-r["original"])*unit*(-1 if vol else 1)) for r in rows]
    stress = None if vol else sum(round(r["stress"]*100) for r in rows)/100
    net = None if vol else sum(round(r["alternative"]*100) for r in rows)/100
    result = dict(missing=0, change=sum(change)/unit/(len(rows) if vol else 1),
                  stressed_change=stress, alternative_net=net,
                  passed=sum(change)>0 and (vol or (net>0 and stress>0)))
    if final:
        result["p"] = sign_flip(change)
    return result


def study(card, now):
    if now.utcoffset() is None:
        raise ValueError("timezone required")
    sessions = calendar()
    data = card["days"] if card else {}
    result = dict(stages={}, series={key:{} for key in ui.KEYS}, complete=False)
    offset = 0
    for name, length in STAGES:
        block = sessions[offset:offset+length]
        offset += length
        elapsed = [day for day, close in block if close <= now]
        result["stages"][name] = dict(start=block[0][0], end=block[-1][0],
                                      sessions_remaining=length-len(elapsed),
                                      unpublished=sum(day not in data for day in elapsed))
        if len(elapsed) < length or max(data, default='') < block[-1][0]:
            return result
        for key, series in result["series"].items():
            rows = [data.get(day, {}).get(key) for day in elapsed]
            series[name] = period(rows, key == "QQQ volatility", name == "test")
    adjusted = holm({k:v["test"].get("p", 1) for k,v in result["series"].items()})
    for key, series in result["series"].items():
        series["adjusted_p"] = adjusted[key]
        series["review_only"] = adjusted[key] <= .05 and all(series[k]["passed"] for k,_ in STAGES)
    result["complete"] = True
    return result


if __name__ == "__main__":
    print(json.dumps(study(ui.load(), datetime.now(timezone.utc)), allow_nan=False))
