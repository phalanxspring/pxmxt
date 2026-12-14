"""Bound Qwen to selecting a comparison from server-validated opportunity metrics."""
import json
import os
from threading import BoundedSemaphore
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.assessments import _completion, _evidence

MAX_REVIEW = 25
MODEL = "qwen/qwen3-14b"
_capacity = BoundedSemaphore(1)


class Comparison(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    focus: Literal["net_pop", "expected_net_pnl", "maximum_loss"]
    preferred_rank: int = Field(ge=1, le=MAX_REVIEW)
    compare_rank: int = Field(ge=1, le=MAX_REVIEW)


def evidence(result):
    return tuple(_evidence(i, item) for i, item in enumerate(result.opportunities[:MAX_REVIEW], 1))


def _match(row):
    return row.strategy, row.contracts


def _metrics(row):
    return row.model_dump(exclude={"contracts"})


async def _choose(rows, prior, host, stale):
    # The model never receives symbols, contract IDs, user input or account data.
    records = []
    for row in rows:
        old = prior.get(_match(row))
        records.append([row.rank, row.strategy, round(row.net_pop*100, 2),
                        round(row.expected_net_pnl, 2), round(row.maximum_loss, 2),
                        old.rank if old else None])
    schema = Comparison.model_json_schema()
    for key in ("preferred_rank", "compare_rank"):
        schema["properties"][key].update(maximum=len(rows))
    request = dict(
        model=MODEL, temperature=0, max_tokens=80,
        response_format={"type":"json_schema","json_schema":{
            "name":"comparison", "strict":True, "schema":schema}},
        messages=[
            {"role":"system","content":(
                ("Historical preview only. Quotes are stale and not executable. " if stale else "") +
                "Review every option row. Columns: rank, strategy, net_pop (% modeled profit "
                "probability), expected_net_pnl ($), maximum_loss ($), previous rank or null. "
                "Choose preferred_rank for the most compelling balance of higher probability, "
                "higher expected net P&L and lower maximum loss. Choose a distinct compare_rank "
                "showing a meaningful trade-off. Set focus to the decisive advantage of the "
                "preferred row over that alternative. Do not assume rank 1 is preferable. "
                "For one row use 1 twice. Return JSON only. /no_think")},
            {"role":"user","content":json.dumps(records, allow_nan=False, separators=(",", ":"))},
        ])
    raw = await _completion(f"http://{host}:1234/v1", request)
    choice = Comparison.model_validate_json(raw)
    if (max(choice.preferred_rank, choice.compare_rank) > len(rows)
            or (len(rows) > 1 and choice.preferred_rank == choice.compare_rank)):
        raise ValueError("Invalid evidence reference")
    return choice


def summary(rows, previous, choice=None, reason=None):
    """Reference the displayed ranks. All numbers come from the discovery service."""
    top = rows[0]
    preferred = rows[choice.preferred_rank-1] if choice else top
    other = rows[choice.compare_rank-1] if choice else rows[min(len(rows)-1, 1)]
    old = next((x for x in previous if _match(x) == _match(top)), None)
    return dict(source="qwen" if choice else "rules", reason=reason, count=len(rows),
                focus=choice.focus if choice else "maximum_loss",
                ranks=[preferred.rank, other.rank] if len(rows)>1 else [1],
                previous=_metrics(old) if old else None,
                changed_leader=bool(previous and (not old or old.rank != 1)))


async def analyze(rows, previous, *, stale=False):
    host = os.getenv("DASHBOARD_QWEN_HOST")
    if not host:
        return summary(rows, previous, reason="not_configured")
    if not _capacity.acquire(blocking=False):
        return summary(rows, previous, reason="busy")
    try:
        choice = await _choose(rows, {_match(x): x for x in previous}, host, stale)
        return summary(rows, previous, choice)
    finally:
        _capacity.release()
