from contextlib import closing
from datetime import timedelta
import sqlite3

import pytest

from app.services import ai_backfill as bf, ai_research as ai
from app.services.qqq_research import encode
from review.backfill_outcomes import summary
from tests.test_ai_backfill import archive, AT, payload


def setup_review(root, pick=2, issue=None):
    slot = archive(root)
    now = AT.timestamp()+600
    with closing(bf.connect(root)) as db, db:
        bf.index_qqq(root, db, now)
        bf.enqueue(db, "private", f"review-{slot}", now, {})
        db.execute("UPDATE jobs SET completed=? WHERE scope='private' OR key LIKE 'regime-%'", (now,))
    bf.finish(root, "qqq", f"review-{slot}", dict(pick=pick, rows=ai.features(payload())), now)
    data = payload(AT+timedelta(seconds=331 if issue == "late" else 300))
    data["prior_slot"] = slot-1 if issue == "wrong" else slot
    data["marks"] = [dict(rank=1, midpoint_pnl=-3),
                     dict(rank=2, midpoint_pnl=None if issue == "gap" else 0)]
    if issue == "duplicate":
        data["marks"].append(data["marks"][0])
    with closing(sqlite3.connect(root/"samples.sqlite")) as db, db:
        db.execute("UPDATE samples SET payload=? WHERE slot=?",
                   (None if issue == "missing" else encode(data), slot+1))
        if issue == "changed":
            initial = payload()
            initial["forecasts"][0]["maximum_loss"] += 1
            db.execute("UPDATE samples SET payload=? WHERE slot=?", (encode(initial), slot))


@pytest.mark.parametrize("rank,delta", [(1, 0), (2, 3)])
def test_readonly_pair(tmp_path, rank, delta):
    setup_review(tmp_path, rank)
    before = {p:p.read_bytes() for p in tmp_path.iterdir()}
    result = summary(tmp_path)
    assert result == summary(tmp_path)
    assert result["counts"] == {"paired": 1}
    assert result["changed_pick"] == rank-1
    assert result["mean_pick_minus_rank_one"] == delta
    assert before == {p:p.read_bytes() for p in tmp_path.iterdir()}


@pytest.mark.parametrize("rank,issue,status", [
    (0, None, "abstained"), (3, None, "invalid"), (True, None, "invalid"),
    (2, "gap", "missing_mark"), (2, "missing", "missing_followup"),
    (2, "duplicate", "invalid"), (2, "wrong", "invalid"),
    (2, "late", "invalid"), (2, "changed", "invalid"),
])
def test_no_fabricated_scores(tmp_path, rank, issue, status):
    setup_review(tmp_path, rank, issue)
    result = summary(tmp_path)
    assert result["counts"] == {status: 1}
    assert result["mean_pick_minus_rank_one"] is None


def test_no_creation(tmp_path):
    with pytest.raises(sqlite3.OperationalError):
        summary(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("first,status", [(1, "paired"), (2, "missing_baseline")])
def test_filtered_ranks(tmp_path, first, status):
    slot = archive(tmp_path)
    data = payload()
    data["forecasts"][0]["rank"] = first
    data["forecasts"][1]["rank"] = 4
    later = payload(AT+timedelta(minutes=5))
    later.update(prior_slot=slot, marks=[dict(rank=r, midpoint_pnl=r) for r in (first, 4)])
    with closing(sqlite3.connect(tmp_path/"samples.sqlite")) as db, db:
        db.executemany("UPDATE samples SET payload=? WHERE slot=?",
                       [(encode(data), slot), (encode(later), slot+1)])
    now = AT.timestamp()+600
    with closing(bf.connect(tmp_path)) as db, db:
        bf.index_qqq(tmp_path, db, now)
    bf.finish(tmp_path, "qqq", f"review-{slot}", dict(pick=4, rows=ai.features(data)), now)
    assert summary(tmp_path)["counts"] == {status: 1}
