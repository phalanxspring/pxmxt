"""Read-only QQQ attribution. A different strike is never an abstention."""
from collections import Counter, defaultdict
import json

from review import regime_shadow as regime, qqq_edge as edge

REVIEWERS = ("primary", "challenger")


def compare(pairs):
    """Value vetoes against the exact same fills, leaving skipped capital idle."""
    lost = [-v for v, keep in pairs if not keep and v < 0]
    missed = [v for v, keep in pairs if not keep and v > 0]
    kept = [v for v, keep in pairs if keep]
    return dict(matched=len(pairs), rejected=len(pairs)-len(kept),
                losses_avoided=len(lost), winners_missed=len(missed),
                saved=round(sum(lost), 2), forgone=round(sum(missed), 2),
                original=round(sum(v for v, _ in pairs), 2) if pairs else None,
                retained=round(sum(kept), 2) if pairs else None,
                delta=round(sum(lost)-sum(missed), 2) if pairs else None)


def read_cases(rows):
    cases = {}
    gaps = Counter()
    for slot, style, raw, states in rows:
        try:
            item = json.loads(raw)
            if not item or item.get("version") != 2:
                gaps["legacy"] += 1
                continue
            picks, options = item["picks"], item["options"]
            state = json.loads(states)
            if not 1 <= len(options) <= 3:
                raise ValueError
            for i, option in enumerate(options, 1):
                if option["id"] != i or not all(edge.finite(option[k]) for k in
                                                ("ev", "cost", "risk", "stop", "target")):
                    raise ValueError
                if min(option["risk"], option["stop"], option["target"]) <= 0 or option["cost"] < 0:
                    raise ValueError
            for arm in ("control", *REVIEWERS):
                pick = picks[arm]
                if pick is not None and (type(pick) is not int or not 0 <= pick <= len(options)):
                    raise ValueError
                if not isinstance(state[arm], str):
                    raise ValueError
            if picks["control"] != int(options[0]["ev"] > 0):
                raise ValueError
            # Managed case decisions use include. The signals table uses pending.
            state = {arm: ("pending" if value == "include" else value)
                     for arm, value in state.items()}
            cases[slot, style] = (options[0], picks, state)
        except (ValueError, TypeError, AttributeError, KeyError):
            gaps["invalid"] += 1
    return cases, dict(gaps)


def rank(cases, frames, profiles):
    """Select one style per slot from the original control menu, before P/L."""
    choices = defaultdict(list)
    for (slot, style), (x, picks, state) in cases.items():
        if state["control"] != "pending" or picks["control"] != 1 or slot*300 not in frames:
            continue
        flags = regime.evaluate(style, x, frames[slot*300], profiles, "control")
        if flags["selection"] and flags["suspension"] and flags["expected"] > 0:
            choices[slot].append((-flags["expected"], x["risk"], style))
    return {slot: min(rows)[2] for slot, rows in choices.items()}


def rejection(cases, controls, frames, selected):
    results = {}
    for arm in REVIEWERS:
        samples = defaultdict(list)
        counts = Counter()
        for key, (x, picks, states) in cases.items():
            slot, style = key
            if states["control"] != "pending" or picks["control"] != 1:
                continue
            pick = picks[arm]
            if pick is None:
                counts["no_review"] += 1
                continue
            if states[arm] != ("pending" if pick else "skip"):
                counts["unavailable"] += 1
                continue
            if pick > 1:
                counts["different_choice"] += 1
                continue
            counts["accepted" if pick else "abstained"] += 1
            r = controls.get(key)
            if not r or r["net"] is None or r.get("managed_pick") != 1:
                counts["no_closed_control"] += 1
                continue
            pair = (r["net"], bool(pick))
            samples["all"].append(pair)
            samples["strategy/"+style].append(pair)
            f = frames.get(slot*300)
            if f:
                samples["regime/"+f["regime"]].append(pair)
                # Evaluate a single intersected policy, never sum overlapping deltas.
                samples["joint"].append((r["net"], bool(pick and r["buffered"]
                                                             and selected.get(slot) == style)))
        results[arm] = dict(coverage=dict(counts), veto=compare(samples.pop("all", [])),
                            joint=compare(samples.pop("joint", [])),
                            breakdown={k: compare(v) for k, v in samples.items()})
    return results


def portfolio(arm, rows, frames, profiles, cached):
    pairs = defaultdict(list)
    gaps = Counter()
    exits = []
    for r in rows:
        if r["underlying"] != "QQQ":
            continue
        style, slot, x, net = r["style"], r["slot"], r["x"], r["net"]
        if net is None:
            gaps["unsettled"] += 1
            continue
        pairs["execution"].append((net, bool(r["buffered"])))
        f = frames.get(slot*300)
        if f:
            flags = regime.evaluate(style, x, f, profiles, arm)
            pairs["regime"].append((net, bool(flags["regime"] and flags["persistence"]
                                               and flags["reversal"] and flags["suspension"])))
            pairs["asymmetry"].append((net, flags["asymmetry"]))
        else:
            gaps["no_frame"] += 1
        sample = cached.get((arm, style, slot, "QQQ", r["entered"]))
        rule = regime.stop_rule(style, x)
        if not sample or not sample["marks"]:
            gaps["no_marks"] += 1
        elif rule not in sample["results"]:
            gaps["no_exit_trigger"] += 1
        else:
            alternative = sample["results"][rule].get(1)
            if edge.finite(alternative):
                exits.append((sample, alternative))
            else:
                gaps["unpriced_exit"] += 1
    return dict(filters={k: compare(pairs[k]) for k in ("regime", "asymmetry", "execution")},
                exit=regime.stops.score(exits), gaps=dict(gaps))


def study(engine, session, now, frames):
    from review.shadow_engine import query, ARMS
    day = session.session_date
    rows = query(engine.root/edge.STUDY,
                 "SELECT slot,style,memory,states FROM cases WHERE day=? AND slot BETWEEN ? AND ?",
                 (str(day), int(session.market_open.timestamp()//300), int(now//300)))
    cases, gaps = read_cases(rows)
    profiles, invalid = regime.prior(engine.root, day)
    selected = rank(cases, frames, profiles)
    controls = {(r["slot"], r["style"]): r for r in engine.trials["control"]}
    selection = [(r["net"], selected.get(slot) == style)
                 for (slot, style), r in controls.items()
                 if r["net"] is not None and r.get("managed_pick") == 1
                 and slot*300 in frames and (slot, style) in cases
                 and cases[slot, style][2]["control"] == "pending"]
    return dict(day=str(day), at=now, mode="shadow", version=1, cases=len(cases),
                case_gaps=gaps, invalid_prior=invalid, selected=selected,
                strategy=compare(selection), reviewers=rejection(cases, controls, frames, selected),
                portfolios={a: portfolio(a, engine.trials[a], frames, profiles, engine.cached)
                            for a in ARMS})
