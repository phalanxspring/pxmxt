"""On-demand QQQ counterfactuals. No entry, exit or model side effects."""
from contextlib import closing, nullcontext
from datetime import datetime, timezone
from functools import lru_cache
import json

from app.market_calendar import MarketCalendar, get_market_session
from app.services import flow_pairs, session_paper as paper, profit_review


TARGETS = (40, 45, 50, 60, 75)
STOPS = (10, 15, 20)


def spot_at(archive, session, slot):
    if archive is None or slot*300 < session.market_open.timestamp():
        return None
    sample = paper.ai.read_sample(archive, slot)
    if not sample or sample["chain"]["underlying_symbol"] != "QQQ":
        return None
    if int(datetime.fromisoformat(sample["at"]).timestamp()) // 300 != slot:
        return None
    return sample["chain"]["underlying_price"]


def tighter(x, entered, closed, net, pct, books):
    """Replay observed pre-exit books only. Require continuous five-minute coverage."""
    observed = False
    for slot in range(int(entered // 300)+1, int(closed // 300)+1):
        quotes = books(slot)
        cash = paper.cross(x["legs"], quotes, False, entered)
        if cash is None:
            return None
        stamp = max(quotes[k][0] for k, _ in x["legs"])
        if stamp >= closed:
            break
        observed = True
        cost = x["opening_cost"] + sum(.65+paper.impact(*quotes[k][1:]) for k,_ in x["legs"])
        mark = round(x["cash"] + cash - cost, 2)
        if mark <= -x["risk"] * pct / 100:
            return mark
    return net if observed else None


SCENARIOS = ("reward22", "reward25", "reward35", "cost25", "cost50", "cost75",
             "direction", "combined", *(str(n) for n in TARGETS),
             *(f"stop{n}" for n in STOPS), "overlap", "regime", "payout", "expectancy", "net_policy")


def filters(style, signal, prior):
    gain = signal["gain"]
    checks = {f"reward{n}": gain * 100 >= n * signal["risk"] if gain is not None else None
              for n in (22, 25, 35)}
    checks.update({f"cost{n}": signal["cost"] * 100 <= n * signal["target"]
                   for n in (25, 50, 75)})
    aligned = None
    if prior and prior > 0:
        change = signal["spot"] / prior - 1
        bullish = style in ("bull_call", "bull_put", "long_call", "short_put")
        aligned = (change if bullish else -change) >= -.001
    checks["direction"] = aligned
    selected = (checks["reward22"], checks["cost50"], aligned)
    checks["combined"] = all(selected) if None not in selected else None
    return checks


def expanded(terms, closed, net, pct, cutoff, books):
    """First observed exit, including costs, for an existing target winner."""
    if terms["gain"] is None:
        return None
    goal = pct * terms["gain"] / 100
    if terms["trigger_net"] >= goal:
        return closed, net
    until = min(cutoff, closed + 1200)
    for slot in range(int(closed // 300), int(until // 300) + 1):
        quotes = books(slot)
        cash = paper.cross(terms["legs"], quotes, False, closed)
        if cash is None:
            continue
        stamp = max(quotes[k][0] for k, _ in terms["legs"])
        if stamp > until:
            continue
        cost = terms["opening_cost"] + sum(
            .65 + paper.impact(*quotes[k][1:]) for k, _ in terms["legs"])
        pnl = round(terms["cash"] + cash - cost, 2)
        if pnl >= goal or pnl <= -terms["stop"] or stamp >= closed + 900:
            return stamp, pnl
    return None


def summarize(values):
    matched = [(b, r) for b, r in values if r is not None]
    kept = [r for _, r in matched if r is not False]
    original = [b for b, _ in matched]
    omitted = [b for b, r in matched if r is False]
    base, replay = round(sum(original), 2), round(sum(kept), 2)
    return dict(n=len(matched), missing=len(values)-len(matched), kept=len(kept),
                wins=sum(x > 0 for x in kept), original_wins=sum(x > 0 for x in original),
                base=base if matched else None, net=replay if matched else None,
                delta=round(replay-base, 2) if matched else None,
                missed=round(sum(max(x, 0) for x in omitted), 2),
                avoided=round(sum(max(-x, 0) for x in omitted), 2))


def study(rows, prior, books, cutoff, decisions=None):
    cases = {key: [] for key in SCENARIOS}
    busy = {}
    for style, slot, entered, raw, closed, net, reason, signal in rows:
        flags = filters(style, json.loads(signal), prior(slot))
        for key, keep in flags.items():
            cases[key].append((net, net if keep else keep))
        x = json.loads(raw)
        for pct in STOPS:
            value = tighter(x,entered,closed,net,pct,books) if "risk" in x else None
            cases[f"stop{pct}"].append((net,value))
        if decisions is not None:
            flags = decisions[style,slot]
            for key, keep in flags.items():
                cases[key].append((net,net if keep else keep))
        for pct in TARGETS:
            value = net
            if entered <= busy.get((style, pct), 0):
                value = False
            elif reason == "profit target":
                result = expanded(json.loads(raw), closed, net, pct, cutoff, books)
                value = None
                if result:
                    busy[style, pct], value = result
            cases[str(pct)].append((net, value))
    return {k: summarize(v) for k, v in cases.items()}


def report(root, day):
    session = get_market_session(MarketCalendar.NYSE, day)
    if session is None:
        return dict(day=str(day), groups={}, coverage={})
    pairs = flow_pairs.comparison_period(root, day, day, quant=True)
    now = datetime.now(timezone.utc).timestamp()
    rows = []
    if (root / paper.FILE).is_file():
        with closing(paper.read(root / paper.FILE)) as db:
            rows = db.execute("""SELECT t.style,t.slot,t.entered,t.terms,t.closed,t.net,t.reason,s.terms
                FROM trials t JOIN signals s USING(day,symbol,slot,style)
                WHERE t.symbol='QQQ' AND t.day=? AND t.closed IS NOT NULL ORDER BY t.entered""",
                (str(day),)).fetchall()
    groups = {}
    path = root / "samples.sqlite"
    with (closing(paper.read(path)) if path.is_file() else nullcontext()) as archive:
        @lru_cache(maxsize=80)
        def price(slot):
            return spot_at(archive, session, slot)

        def prior(slot):
            return price(slot-3)

        # Decide across strategies before filtering the display. Only prior sessions
        # contribute executed net history. Ignore future exits when checking overlap.
        decisions = {}
        if rows:
            with closing(paper.read(root / paper.FILE)) as db:
                profiles = paper.fill_history.profiles(db, "QQQ", str(day))
            # Rejected trades cannot consume capacity. Resolve simultaneous fills
            # by descending pre-entry EV, then stable strategy name.
            busy = {"overlap":{}, "net_policy":{}}
            ordered = sorted(rows,key=lambda r:(r[2],-json.loads(r[7])["ev"],r[0]))
            for style,slot,entered,_,closed,_,_,raw in ordered:
                signal = json.loads(raw)
                direction = profit_review.side(style)
                market = profit_review.regime(signal["spot"],price(slot-1),prior(slot))
                info = profit_review.economics(style,signal,profiles.get(style,{}),market,set())
                flags = {k:k not in info["blocked"] for k in ("regime","payout","expectancy")}
                if market == "unknown":
                    flags["regime"] = None
                for policy, until in busy.items():
                    keep = bool(direction) and entered > until.get(direction,0)
                    if policy=="net_policy":
                        keep = None if market=="unknown" else keep and all(flags.values())
                    if keep:
                        until[direction] = closed
                    flags[policy] = keep
                decisions[style,slot] = flags

        @lru_cache(maxsize=80)
        def books(slot):
            return {} if archive is None else flow_pairs.observed(archive, slot)

        for style in sorted({"all", *pairs["groups"], *(r[0] for r in rows)}):
            subset = [r for r in rows if style == "all" or r[0] == style]
            scenarios = study(subset, prior, books, min(now, session.market_close.timestamp()-900), decisions)
            group = pairs["groups"].get(style, {})
            groups[style] = dict(closed=len(subset), net=round(sum(r[5] for r in subset), 2),
                                 scenarios=scenarios,
                                 models={k: {m: v for m, v in stats.items() if m != "points"}
                                         for k, stats in group.items() if k != "matched"})
        books.cache_clear()
    return dict(day=str(day), groups=groups, coverage=pairs["coverage"], reviews=profit_review.results(root,day))
