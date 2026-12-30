"""Read-only vote and signal reconciliation. Run after scan completion."""
from collections import Counter
from contextlib import closing
from datetime import date
import json

from app.services import flow_pairs, session_paper
from app.services.managed_study import ARMS
from app.services.managed_policy import START


def audit(root, day):
    counts = Counter()
    votes = Counter()
    expected = set()
    selected = {}
    with closing(session_paper.read(root / session_paper.STUDY)) as db:
        db.execute("BEGIN")
        cases = {}
        ranked = set()
        for slot, style, raw, memory in db.execute(
                "SELECT slot,style,states,memory FROM cases WHERE day=?", (str(day),)):
            states = json.loads(raw)
            info = json.loads(memory or "null") or {}
            if info.get("version") != 2:
                cases[slot, style] = states
                continue
            ranked.add(slot)
            counts["ranked_cases"] += 1
            picks = info["picks"]
            if any(picks.get(a) is None for a in ARMS):
                counts["incomplete"] += 1
            elif len(set(picks.values())) > 1:
                counts["ranked_splits"] += 1
            for arm in ARMS:
                state = states.get(arm)
                index = picks.get(arm)
                if state == "include":
                    expected.add((slot, style, arm))
                    selected[slot, style, arm] = index
                if index is None:
                    valid = state == "no review"
                elif index == 0:
                    valid = state in ("skip", "busy", "expired")
                else:
                    valid = state in ("include", "busy", "expired", "capacity")
                if not valid:
                    counts["routing_errors"] += 1
        signals = set()
        for slot, style, arm, terms in db.execute(
                "SELECT slot,style,symbol,terms FROM signals WHERE day=?", (str(day),)):
            key = slot, style, arm
            signals.add(key)
            if key in selected and json.loads(terms).get("managed_pick") != selected[key]:
                counts["pick_mismatches"] += 1
        fills = set(db.execute("SELECT slot,style,symbol FROM trials WHERE day=?", (str(day),)))
    if day >= START:
        return dict(counts, unmatched_cases=len(cases), signal_mismatches=len(signals ^ expected),
                    orphan_fills=len(fills - signals), signals=len(signals), fills=len(fills))
    with closing(session_paper.read(root / flow_pairs.FILE)) as db:
        for slot, raw, baseline, challenger in db.execute(
                "SELECT slot,candidates,baseline,challenger FROM pairs WHERE day=?", (str(day),)):
            if slot in ranked:
                continue
            counts["scans"] += 1
            control = json.loads(baseline or "{}")
            full = json.loads(challenger or "{}")
            for style, item in json.loads(raw).items():
                verdict = (item["decision"], control.get(style), full.get(style))
                if any(v not in ("include", "skip") for v in verdict):
                    counts["incomplete"] += 1
                    continue
                votes["/".join(verdict)] += 1
                states = cases.pop((slot, style), None)
                if states is None:
                    counts["unmatched"] += 1
                    continue
                for arm, choice in zip(ARMS, verdict):
                    state = states.get(arm)
                    if state == "include":
                        expected.add((slot, style, arm))
                    if state not in (choice, "busy", "expired") and not (
                            state == "capacity" and choice == "include"):
                        counts["routing_errors"] += 1
                if len(set(verdict)) > 1:
                    if all(states.get(a) == "busy" for a in ARMS):
                        counts["split_all_busy"] += 1
                    elif any((slot, style, a) in signals for a in ARMS):
                        counts["split_with_signal"] += 1
                    else:
                        counts["split_without_signal"] += 1
    return dict(counts, votes=dict(votes), unmatched_cases=len(cases),
                signal_mismatches=len(signals ^ expected), orphan_fills=len(fills - signals),
                signals=len(signals), fills=len(fills))


if __name__ == "__main__":
    import sys
    print(json.dumps(audit(session_paper.ROOT, date.fromisoformat(sys.argv[1])), sort_keys=True))
