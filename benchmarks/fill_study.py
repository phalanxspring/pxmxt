"""Offline 60-second full-fill calibration with a chronological holdout.

Run python -m benchmarks.fill_study < anonymized.jsonl in the checkout.
Each line is one completed 60s observation including unfilled/partial orders.
Use unique synthetic IDs, never brokerage identifiers or personal data.
"""
from collections import defaultdict
import json
import sys

from pydantic import BaseModel, ConfigDict, Field

from app.analytics.research_models import fill_calibration


class Outcome(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    sample: int = Field(ge=0)
    start_utc_seconds: int = Field(gt=0)
    strategy: str = Field(pattern="^(bull_put|bear_put|bull_call|bear_call|long_call|long_put)$")
    quantity: int = Field(ge=1,le=100)
    displayed_size: int = Field(ge=0)
    improvement_cents: int = Field(ge=-100000,le=100000)
    full_by_60s: bool


def evaluate(lines):
    seen = set()
    groups = defaultdict(list)
    for line in lines:
        row = Outcome.model_validate_json(line)
        if row.sample in seen:
            raise ValueError("Duplicate sample")
        seen.add(row.sample)
        cohort = (row.strategy,row.quantity,row.improvement_cents,row.displayed_size>=row.quantity)
        groups[cohort].append(dict(resolved=row.start_utc_seconds+60,filled=row.full_by_60s))
    for cohort,rows in sorted(groups.items()):
        rows.sort(key=lambda x:x["resolved"])
        split = 4*len(rows)//5
        holdout = rows[split:]
        train = fill_calibration(rows,holdout[0]["resolved"]-61)
        result = dict(cohort=cohort,observations=len(rows),calibration=train)
        if train:
            result["holdout"] = len(holdout)
            result["brier"] = sum((x["filled"]-train["rate"])**2 for x in holdout)/len(holdout)
        yield result


if __name__=="__main__":
    try:
        print(json.dumps(list(evaluate(sys.stdin)),allow_nan=False))
    except ValueError:
        sys.exit("Invalid or duplicate observation")
