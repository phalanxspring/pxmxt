"""Offline, retrospective QQQ comparisons. Run with python -m review.backfill_outcomes ROOT."""
import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime
import gzip
import json
import math
import sqlite3
import zlib
from pathlib import Path

from app.services import ai_research as ai


def timestamp(sample):
    at = datetime.fromisoformat(sample["at"])
    if at.utcoffset() is None:
        raise ValueError("Missing timezone")
    return at.timestamp()


def compare(source, key, observed, details, result):
    job, report = json.loads(details), json.loads(result)
    slot = int(observed) // ai.PERIOD
    if (key != f"review-{slot}" or job["at"] != observed or job["kind"] != "review"
            or job["symbol"] != "QQQ" or job.get("retrospective") is not True
            or job.get("stale")):
        return "invalid", None
    pick = report["pick"]
    if type(pick) is not int or pick < 0:
        return "invalid", None
    if not pick:
        return "abstained", None
    original = ai.read_sample(source, slot)
    if not original or timestamp(original) != observed or ai.features(original) != job["rows"]:
        return "invalid", None
    ranks = [row["rank"] for row in job["rows"]]
    if (any(type(rank) is not int or rank < 1 for rank in ranks)
            or len(set(ranks)) != len(ranks) or pick not in ranks):
        return "invalid", None
    if 1 not in ranks:
        return "missing_baseline", None
    if any(any(row[k] != annotated[k] for k in row)
           for row, annotated in zip(job["rows"], report["rows"], strict=True)):
        return "invalid", None
    later = ai.read_sample(source, slot+1)
    if not later:
        return "missing_followup", None
    end = timestamp(later)
    if (later["prior_slot"] != slot or int(end)//ai.PERIOD != slot+1
            or not 270 <= end-observed <= 330):
        return "invalid", None
    marks = {}
    for row in later["marks"]:
        rank = row["rank"]
        if type(rank) is not int or rank in marks:
            return "invalid", None
        marks[rank] = row["midpoint_pnl"]
    values = marks.get(pick), marks.get(1)
    if None in values:
        return "missing_mark", None
    if not all(type(v) in (int, float) and math.isfinite(v) for v in values):
        return "invalid", None
    return "paired", (pick, *values)


def readonly(path):
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=1)


def summary(root, limit=500):
    if not 1 <= limit <= 5000:
        raise ValueError("Choose 1 to 5000 reviews")
    counts = Counter()
    pairs = []
    with closing(readonly(root/"backfill.sqlite")) as jobs, \
            closing(readonly(root/"samples.sqlite")) as source:
        source.execute("BEGIN")
        for row in jobs.execute("""SELECT key, observed, details, result FROM jobs
                WHERE scope='qqq' AND key GLOB 'review-*' AND completed IS NOT NULL
                ORDER BY observed DESC,key LIMIT ?""", (limit,)):
            try:
                status, pair = compare(source, *row)
            except (KeyError, IndexError, TypeError, ValueError, ArithmeticError,
                    AttributeError, EOFError, gzip.BadGzipFile, zlib.error):
                status, pair = "invalid", None
            counts[status] += 1
            if pair:
                pairs.append(pair)
    return dict(cohort="QQQ retrospective only, five-minute midpoint estimates, no fills",
                reviewed=sum(counts.values()), counts=dict(counts),
                changed_pick=sum(rank != 1 for rank, _, _ in pairs),
                mean_pick_minus_rank_one=round(math.fsum(a-b for _, a, b in pairs)
                                               / len(pairs), 4) if pairs else None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--limit", type=int, default=500)
    args = parser.parse_args()
    print(json.dumps(summary(args.root, args.limit), allow_nan=False, indent=2))
