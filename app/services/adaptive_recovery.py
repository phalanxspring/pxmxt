"""Read-only recovery study. Never send replay outcomes to the order worker."""
from contextlib import ExitStack, closing
from datetime import date, datetime, timezone
from functools import lru_cache
import json

from app.market_calendar import MarketCalendar, get_market_session
from app.services import flow_pairs, session_paper as paper


def recovery(path, end, net, floor, lag):
    previous = net
    for i, (stamp, value) in enumerate(path):
        if stamp > end + 1200:
            break
        if value <= floor or value >= 0 or value <= previous or stamp >= end + 900:
            return path[i + lag] if i + lag < len(path) else None
        previous = value
    return None


def compare(rows, pct, lag, path):
    busy = {}
    original, replay, blocked = [], [], []
    missing = better = worse = recovered = 0
    for day, symbol, style, entered, raw, end, net, reason in rows:
        if end is None:
            continue
        key = day, symbol, style
        if entered <= busy.get(key, 0):
            blocked.append(net)
            original.append(net)
            continue
        value = net
        if reason == "protective stop":
            terms = json.loads(raw)
            floor = -terms["stop"] * pct / 25
            if terms["trigger_net"] > floor:
                result = recovery(path(day, symbol, raw, end), end, net, floor, lag)
                if result is None:
                    missing += 1
                    continue
                busy[key], value = result
                better += value > net
                worse += value < net
                recovered += net < 0 <= value
        original.append(net)
        replay.append(value)

    def stats(values):
        return dict(n=len(values), wins=sum(x > 0 for x in values),
                    net=round(sum(values), 2) if values else None)

    return dict(cap=pct, lag=lag, baseline=stats(original), adaptive=stats(replay),
                delta=round(sum(replay)-sum(original), 2) if replay else None,
                blocked=len(blocked), blocked_net=round(sum(blocked), 2),
                missing=missing, better=better, worse=worse, recovered=recovered)


def report(root, start, end):
    now = datetime.now(timezone.utc).timestamp()
    groups = []
    with ExitStack() as stack:
        def source(name):
            path = root / name
            return stack.enter_context(closing(paper.read(path))) if path.is_file() else None

        archive = source("samples.sqlite")

        @lru_cache(maxsize=16)
        def books(slot):
            return flow_pairs.observed(archive, slot)

        @lru_cache(maxsize=90)
        def cutoff(day):
            session = get_market_session(MarketCalendar.NYSE, date.fromisoformat(day))
            return session.market_close.timestamp() - 900

        @lru_cache(maxsize=4096)
        def path(day, symbol, raw, closed):
            if symbol == "NDX" or archive is None:
                return []
            until = min(now, cutoff(day), closed + 1800)
            terms = json.loads(raw)
            legs = terms["legs"]
            observations = []
            for slot in range(int(closed // 300), int(until // 300) + 1):
                book = books(slot)
                cash = paper.cross(legs, book, False, closed)
                if cash is None:
                    continue
                stamp = max(book[k][0] for k, _ in legs)
                if stamp <= until:
                    costs = terms["opening_cost"] + sum(
                        .65 + paper.impact(*book[k][1:]) for k, _ in legs)
                    observations.append((stamp, round(terms["cash"] + cash - costs, 2)))
            return sorted(observations)

        for name, arms in ((paper.FILE, ("operational",)),
                           (paper.STUDY, ("primary", "control", "challenger"))):
            db = source(name)
            rows = db.execute("""SELECT day,symbol,style,entered,terms,closed,net,reason
                FROM trials WHERE day BETWEEN ? AND ? ORDER BY entered""",
                (start.isoformat(), end.isoformat())).fetchall() if db else []
            for arm in arms:
                subset = [r for r in rows if arm == "operational" or r[1] == arm]
                closed = [r for r in subset if r[5] is not None]
                groups.append(dict(arm=arm, open=len(subset)-len(closed), closed=len(closed),
                    net=round(sum(r[6] for r in closed), 2) if closed else None,
                    wins=sum(r[6] > 0 for r in closed),
                    stops=sum(r[7] == "protective stop" for r in closed),
                    cases=[compare(subset, cap, lag, path)
                           for cap in (30, 35, 40) for lag in (0, 1)]))
        books.cache_clear()
        path.cache_clear()
    return dict(start=start.isoformat(), end=end.isoformat(), groups=groups)
