"""Bound Qwen to selecting a comparison from server-validated opportunity metrics."""
import json
import os
from threading import BoundedSemaphore
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.services.assessments import _completion, _evidence

MODEL = "qwen/qwen3-14b"
_capacity = BoundedSemaphore(1)


class Comparison(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    focus: Literal["net_pop", "expected_net_pnl", "maximum_loss"]
    compare_rank: int = Field(ge=1, le=10)


def evidence(result):
    return tuple(_evidence(i, item) for i, item in enumerate(result.opportunities[:10], 1))


def _match(row):
    return row.strategy, row.contracts


def _metrics(row):
    return row.model_dump(exclude={"contracts"})


async def _choose(rows, prior, host, stale):
    # The model never receives symbols, contract IDs, user input or account data.
    records = []
    for row in rows:
        old = prior.get(_match(row))
        records.append(dict(current=_metrics(row), previous=_metrics(old) if old else None))
    schema = Comparison.model_json_schema()
    schema["properties"]["compare_rank"].update(minimum=min(2, len(rows)), maximum=len(rows))
    request = dict(
        model=MODEL, temperature=0, max_tokens=80,
        response_format={"type":"json_schema","json_schema":{
            "name":"comparison", "strict":True, "schema":schema}},
        messages=[
            {"role":"system","content":(
                ("Historical preview only. Quotes are stale and not executable. " if stale else "") +
                "Review the ranked options. Contrast rank 1 with the alternative showing the "
                "most meaningful trade-off between modeled probability of profit (net_pop), "
                "expected net P&L and maximum loss. Consider changes since the previous sample. "
                "Choose the metric that best explains this contrast and the alternative's current "
                "rank. Only use rank 1 when it is the only row. Return JSON only. /no_think")},
            {"role":"user","content":json.dumps(records, allow_nan=False)},
        ])
    raw = await _completion(f"http://{host}:1234/v1", request)
    choice = Comparison.model_validate_json(raw)
    if not min(2, len(rows)) <= choice.compare_rank <= len(rows):
        raise ValueError("Invalid evidence reference")
    return choice


def summary(rows, previous, choice=None, reason=None):
    """Reference the displayed ranks. All numbers come from the discovery service."""
    top = rows[0]
    other = rows[choice.compare_rank-1] if choice else rows[min(len(rows)-1, 1)]
    old = next((x for x in previous if _match(x) == _match(top)), None)
    return dict(source="qwen" if choice else "rules", reason=reason, count=len(rows),
                focus=choice.focus if choice else "maximum_loss",
                ranks=[1, other.rank] if len(rows)>1 else [1],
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
