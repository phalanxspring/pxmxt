"""QQQ only. Replay observed entries with no replacements or trading access."""
from datetime import date
from decimal import Decimal

from app.services.session_risk import previous
from review.qqq_edge import finite

FIRST = date(2026, 12, 30)
BULLISH = ("bull_call", "bull_put")


def weak(spot, close):
    if not all(finite(x) and x > 0 for x in (spot, close)):
        return None
    # Match the flat band exactly at the half-percent boundary.
    return Decimal(str(spot)) < Decimal(str(close)) * Decimal("0.995")


def stats(values):
    n = len(values)
    wins = sum(v > 0 for v in values)
    return dict(n=n, wins=wins, losses=sum(v < 0 for v in values),
                flat=values.count(0), rate=wins/n if n else None,
                net=round(sum(values), 2) if n else None)


def compare(rows, close):
    kept, skipped = [], []
    unknown = pending = pending_skip = unresolved = other = 0
    for r in rows:
        if r["underlying"] != "QQQ":
            other += 1
            continue
        veto = r["style"] in BULLISH and weak(r.get("decision_spot"), close)
        if veto is None:
            unknown += 1
        elif r["unresolved"]:
            unresolved += 1
        elif r["closed"] is None:
            pending += 1
            pending_skip += int(veto)
        else:
            (skipped if veto else kept).append(r["net"])
    base = stats(kept + skipped)
    alt = stats(kept)
    if base["n"] and not kept:
        alt["net"] = 0.0
    return dict(original=base, retained=alt, skipped=stats(skipped),
                delta=round(-sum(skipped), 2) if base["n"] else None,
                avoided=round(-sum(v for v in skipped if v < 0), 2),
                forgone=round(sum(v for v in skipped if v > 0), 2),
                unknown=unknown, pending=pending, pending_skip=pending_skip,
                unresolved=unresolved, non_qqq=other)


def study(root, session, now, portfolios, invalid):
    from review.shadow_engine import query
    prior = previous(session.session_date)
    data = query(root/"historical-qqq-v1.sqlite",
                 "SELECT close, received FROM sessions WHERE symbol='QQQ' AND day=?",
                 (str(prior),))
    close = None
    if len(data) == 1:
        price, received = data[0]
        if (finite(price) and price > 0 and finite(received)
                and 0 < received < session.market_open.timestamp()):
            close = price
    results = {}
    for arm, rows in portfolios.items():
        results[arm] = dict(invalid=invalid[arm], total=compare(rows, close),
                            strategies={k:compare([r for r in rows if r["style"] == k], close)
                                        for k in BULLISH})
    return dict(day=str(session.session_date), at=now, version=1, mode="shadow",
                closed=now >= session.market_close.timestamp(), prior=str(prior),
                threshold_pct=-0.5, prior_available=close is not None, portfolios=results)


def replay(root, day, now):
    from app.market_calendar import MarketCalendar, get_market_session
    from review import shadow_engine as engine
    session = get_market_session(MarketCalendar.NYSE, day)
    if not session or day < FIRST or now < session.market_close.timestamp():
        raise ValueError("Completed trading day required")
    portfolios, invalid = {}, {}
    for filename, symbols in ((engine.edge.FILE, ("QQQ", "NDX")),
                              (engine.edge.STUDY, engine.edge.ARMS)):
        groups, issues = engine.load_trials(root, session, session.market_close.timestamp(),
                                            filename, symbols)
        for arm in (("operational",) if filename == engine.edge.FILE else symbols):
            portfolios[arm], invalid[arm] = groups[arm], issues[arm]
    return study(root, session, now, portfolios, invalid)


if __name__ == "__main__":
    import json
    from pathlib import Path
    import sys
    import time
    print(json.dumps(replay(Path(sys.argv[1]), date.fromisoformat(sys.argv[2]), time.time()),
                     allow_nan=False, indent=2))
