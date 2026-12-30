"""Read completed shadow and paper-close JSON only. Emit private standalone HTML."""
from datetime import date, datetime, timedelta, timezone
import json
import math
from pathlib import Path
import sys

from app.market_calendar import MarketCalendar, get_market_session
from review.qqq_edge import ARMS, interval

PORTFOLIOS = ("operational", *ARMS)
CAPS = (500, 750, 1000)


def require(ok):
    if not ok:
        raise ValueError("unmatched evidence")


def number(value):
    require(type(value) in (int, float) and math.isfinite(value))
    return value


def count(value):
    require(type(value) is int and value >= 0)
    return value


def outcome(row):
    n = count(row["closed"])
    require(count(row["accepted"]) == n and count(row["wins"]) <= n)
    if not n:
        require(row["net"] is None and row["stressed"] is None)
        return 0, 0
    net, stress = number(row["net"]), number(row["stressed"])
    require(stress <= net)
    return net, stress


def reconcile(p, ledger):
    base = p["execution"]["recorded"]
    outcome(base)
    require(count(p["invalid"]) == 0)
    coverage = ledger["coverage"]
    require(all(count(coverage.get(k, 0)) == 0 for k in ("invalid", "open", "unresolved")))
    require(count(coverage.get("closed", 0)) == count(ledger["closed"]) == base["closed"])
    require(count(ledger["recorded_wins"]) == base["wins"] and ledger["recorded_net"] == base["net"])
    return base


def compare(base, trial, total):
    a, b = outcome(base)
    x, y = outcome(trial)
    require(max(base["closed"], trial["closed"]) <= total)
    return dict(n=total, original=a, alternative=x, stress=round(y-b, 2),
                before=base["closed"], after=trial["closed"])


def stop(p, ledger, total, errors):
    require("seconds" not in errors)
    detail = p["adaptive"]["closed"]
    for source in (detail, ledger):
        require(source["verified"] == total and source["unobserved"] == 0)
        require(source["seconds"].get("valid", 0) > 0)
    a, b = [s["rules"]["adaptive"] for s in (detail, ledger)]
    row = a["by_delay"]["1"]
    require(a["triggered"] == b["triggered"] and row == b["by_delay"]["1"])
    if not a["triggered"]:
        require(row is None)
        return dict(status="no trigger")
    require(row and count(row["n"]) == count(a["triggered"]) <= total)
    x, y = number(row["original"]), number(row["alternative"])
    require(round(y-x, 2) == number(row["delta"]) >= number(row["stressed_delta"]))
    return dict(n=row["n"], original=x, alternative=y, stress=row["stressed_delta"])


def forecast(v, close):
    # Regular-session midpoint samples exclude the closing instant. Never drop
    # an interior hole or replace the absent endpoint with a different price.
    rows = [r for r in v["forecasts"] if not (
        number(r["slot"]) + 1800 == close and r["realized_bp"] is None)]
    require(count(v["scored"]) == len(rows) > 0)
    require(len({r["slot"] for r in rows}) == len(rows))
    def mae(key):
        return round(sum(abs(number(r[key])-number(r["realized_bp"])) for r in rows)/len(rows), 4)
    require(mae("vol_bp") == v["model_mae"] and mae("base_bp") == v["baseline_mae"])
    return dict(n=len(rows), original=v["baseline_mae"], alternative=v["model_mae"])


def read(path, day):
    def unique(items):
        obj = dict(items)
        require(len(obj) == len(items))
        return obj
    obj = json.loads(path.read_text(), object_pairs_hook=unique)
    require(obj["day"] == str(day))
    return obj


def session_rows(folder, evidence, day, close, now):
    result = {}
    def add(name, fn):
        try:
            result[name] = fn()
        except (ValueError, KeyError, AttributeError, TypeError, OverflowError):
            result[name] = dict(status="evidence gap")
    try:
        s = read(folder / f"{day}.json", day)
        require(s["phase"] == "closed" and close+60 <= number(s["at"]) <= now)
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return {"gap": "missing or incomplete shadow close"}
    add("QQQ volatility", lambda: forecast(s["volatility"], close))
    try:
        actual = read(evidence / f"close-{day}.json", day)
        require(datetime.fromisoformat(actual["close"]).timestamp() == close and
                datetime.fromisoformat(actual["close"]).tzinfo is not None)
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        result["gap"] = "missing or invalid paper close"
        return result
    for arm in PORTFOLIOS:
        try:
            p, ledger = s["portfolios"][arm], actual["portfolios"][arm]
            base = reconcile(p, ledger)
        except (ValueError, KeyError, AttributeError, TypeError, OverflowError):
            result[arm] = dict(status="ledger mismatch or incomplete")
            continue
        total = base["closed"]
        if not total:
            result[arm] = dict(status="no closed trades")
            continue
        for variant in ("half_target", "buffered"):
            add(f"{arm} execution {variant}", lambda: compare(base, p["execution"][variant], total))
        for cap in CAPS:
            add(f"{arm} allocation {cap}", lambda: compare(
                p["allocation"][f"fixed_{cap}"], p["allocation"][f"adaptive_{cap}"], total))
        add(f"{arm} adaptive 1s", lambda: stop(p, ledger, total, s["errors"]))
    return result


def build(folder, evidence, start, end, now):
    require(now.utcoffset() is not None and 0 <= (end-start).days <= 366)
    days = {}
    while start <= end:
        session = get_market_session(MarketCalendar.NYSE, start)
        if session and now >= session.market_close + timedelta(minutes=1):
            days[str(start)] = session_rows(folder, evidence, start, session.market_close.timestamp(), now.timestamp())
        start += timedelta(days=1)
    summary = {}
    for key in sorted(set().union(*(d.keys() for d in days.values())) - {"gap", *PORTFOLIOS}):
        rows = [d[key] for d in days.values() if key in d and "n" in d[key]]
        vol = key == "QQQ volatility"
        delta = [(r["alternative"]-r["original"])*(-1 if vol else 1) for r in rows]
        bounds = interval(delta)
        stress = None if vol or not rows else round(sum(r["stress"] for r in rows), 2)
        ready = bool(bounds and bounds[0] > 0 and len(rows) == len(days)
                     and (vol or (stress > 0 and sum(r["alternative"] for r in rows) > 0)))
        summary[key] = dict(sessions=len(rows), observations=sum(r["n"] for r in rows),
                            mean=round(sum(delta)/len(rows), 4) if rows else None,
                            interval=bounds, stress=stress, review=ready)
    return dict(days=days, summary=summary)


if __name__ == "__main__":
    folder, evidence, start, end = sys.argv[1:]
    data = build(Path(folder), Path(evidence), date.fromisoformat(start), date.fromisoformat(end),
                 datetime.now(timezone.utc))
    template = Path(__file__).with_suffix(".html").read_text()
    print(template.replace("/*DATA*/", json.dumps(data, allow_nan=False).replace("<", r"\u003c")))
