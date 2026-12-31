"""Paired, aggregate-only index of completed continuous shadow comparisons."""
from datetime import date, datetime, timedelta
from functools import lru_cache
import json
import math
from pathlib import Path
from statistics import mean, stdev
from zoneinfo import ZoneInfo

from app.market_calendar import MarketCalendar, get_market_session
from app.services.shadow_dashboard import ARMS

ROOT = Path.home()/".local/share/pxmxt-shadow/results"
FIRST = date(2026, 12, 31)
FILTERS = ("regime", "selection", "persistence", "reversal", "asymmetry", "strike", "suspension", "allocation")
STOPS = ("adaptive", "confirmed", "profit_lock", "half_stop")
LOCKS = ("fixed_50", "fixed_100", "fixed_150", "fixed_250", "fixed_350", "fixed_500",
         "first_risk", "trailing", "regime", "continuation")
GROUPS = {
    "regime": (*FILTERS, "ratio_2", "ratio_4", "ratio_5", "analogues", *STOPS),
    "profit": LOCKS,
    "qwen-attribution": ("primary_veto", "primary_joint", "challenger_veto", "challenger_joint",
                         "strategy", "regime", "asymmetry", "execution", "exit"),
    "put-recovery": ("adaptive",),
}


def num(v):
    if type(v) not in (float, int) or not math.isfinite(v) or abs(v) > 1e10:
        raise ValueError
    return v


def sample(n, base, alt, delta, changed=True):
    if type(n) is not int or not 0 < n <= 100000 or round(num(alt)-num(base), 2) != num(delta):
        raise ValueError
    return n, base, alt, delta, changed


def extract(group, doc, arm):
    rows = {}

    def pair(key, r, count, a, b):
        if r and r[count]:
            rows[key] = sample(r[count], r[a], r[b], r["delta"])

    if group == "profit":
        if doc["unit"] != "USD cents" or doc["sample"] != "forward":
            raise ValueError
        p = doc["portfolios"][arm]
        base = p["baseline"]
        if base["closed"] and not base["pending_exit"]:
            for k in LOCKS:
                v = p[k]
                if v["missing_frames"] or v["pending_exit"]:
                    continue
                if v["closed"]+v["avoided"] != base["closed"]:
                    raise ValueError
                rows[k] = sample(base["closed"], num(base["net"])/100, num(v["net"])/100,
                                 num(v["delta"])/100, v["avoided"] > 0)
    elif group == "regime":
        p = doc["portfolios"][arm]
        for k in FILTERS:
            pair(k, p["filters"][k], "matched", "baseline", "net")
        for k in ("ratio_2", "ratio_4", "ratio_5"):
            pair(k, p["sensitivity"].get(k), "matched", "baseline", "net")
        f = doc["forecasts"]
        if f["n"]:
            rows["analogues"] = sample(f["n"], num(f["baseline_brier"]), num(f["reversal_brier"]),
                                        round(f["reversal_brier"]-f["baseline_brier"], 2))
        for k in STOPS:
            scores = [s["rules"][k]["one_second"] for s in p["stops"].values() if k in s["rules"]]
            valid = [sample(s["n"], s["original"], s["alternative"], s["delta"]) for s in scores if s]
            if valid:
                rows[k] = sample(*(round(sum(x), 2) for x in list(zip(*valid))[:4]))
    elif group == "qwen-attribution":
        gaps = doc["receipt_gaps"]
        if not gaps["control"] and not doc["case_gaps"].get("invalid"):
            for name in ("primary", "challenger"):
                for test in ("veto", "joint"):
                    pair(name+"_"+test, doc["reviewers"][name][test], "matched", "original", "retained")
            pair("strategy", doc["strategy"], "matched", "original", "retained")
        if not gaps[arm]:
            p = doc["portfolios"][arm]
            for k in ("regime", "asymmetry", "execution"):
                pair(k, p["filters"][k], "matched", "original", "retained")
            pair("exit", p["exit"], "n", "original", "alternative")
    else:
        marks = [v["second_marks"] for v in doc["paths"] if v["state"] == "selected"]
        good = [m for m in marks if all(m[k]["state"] == "observed" for k in ("fixed","adaptive"))]
        if len(good) != doc["paired"]:
            raise ValueError
        if good:
            a, b = [round(sum(num(m[k]["net"]) for m in good), 2) for k in ("fixed","adaptive")]
            rows["adaptive"] = sample(len(good), a, b, round(b-a, 2))
    return rows


@lru_cache(maxsize=1500)
def read_day(path, stamp, group, day, close):
    with path.open("rb") as src:
        raw = src.read(4_000_001)
    if len(raw) > 4_000_000:
        raise ValueError
    doc = json.loads(raw)
    if (doc["day"] != day or doc["version"] != 1 or num(doc["at"]) < close
            or doc.get("closed", True) is not True):
        raise ValueError
    return doc["at"], {a:extract(group, doc, a) for a in ARMS}


def summarize(group, key, values, period):
    valid = [v for v in values if v]
    rows = [v for v in values[-period:] if v]
    changed = [v[3] for v in valid if v[4]]
    count = len(changed)
    state = "Evidence only"
    if group == "profit":
        state = "Collecting"
        if count >= 20:
            state = "Review only" if mean(changed) > 2*stdev(changed)/math.sqrt(count) else "Uncertain edge"
    if key == "analogues":
        state = "Forecast only"
    if group == "put-recovery":
        state = "Research only"
    a, b = (None, None)
    if rows:
        a, b = [sum(r[i] for r in rows) for i in (1, 2)]
        if key == "analogues":
            a, b = a/len(rows), b/len(rows)
    delta = None if a is None else (a-b if key == "analogues" else round(b-a, 2))
    return dict(key=key, days=len(rows), n=sum(r[0] for r in rows), base=a, alternative=b,
                delta=delta, evidence=count, state=state)


def load(arm, period, now=None):
    if arm not in ARMS or period not in (5, 20, 60, 366):
        raise ValueError
    now = now or datetime.now(ZoneInfo("America/New_York"))
    days = []
    day = now.date()
    while day >= FIRST and len(days) < 366:
        session = get_market_session(MarketCalendar.NYSE, day)
        if session and session.market_close <= now:
            days.append((str(day), session.market_close.timestamp()))
        day -= timedelta(days=1)
    groups = {}
    for group, keys in GROUPS.items():
        samples = []
        invalid = 0
        for day, close in reversed(days):
            path = ROOT/f"{group}-{day}.json"
            try:
                stamp, data = read_day(path, path.stat().st_mtime_ns, group, day, close)
                if stamp > now.timestamp():
                    raise ValueError
                samples.append(data[arm])
            except FileNotFoundError:
                samples.append({})
            except (KeyError, TypeError, ValueError, OSError, ArithmeticError, RecursionError, AttributeError):
                invalid += 1
                samples.append({})
        groups[group] = dict(invalid=invalid, rows=[
            summarize(group, k, [s.get(k) for s in samples], period) for k in keys])
    from app.services import managed_board
    return dict(managed=managed_board.load(ROOT, arm, period, now, days, FIRST),
                groups=groups, sessions=min(len(days), period), through=days[0][0] if days else None)
