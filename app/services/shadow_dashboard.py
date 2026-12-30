"""Bounded aggregate exchange between the offline closing study and the paired dashboard."""
from datetime import date
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FILE = Path.home() / "Downloads/QQQ-scorecard/dashboard.json"
ARMS = ("operational", "primary", "control", "challenger")
POLICIES = ("execution half_target", "execution buffered", "allocation 500",
            "allocation 750", "allocation 1000", "adaptive 1s")
KEYS = ("QQQ volatility", *(f"{arm} {policy}" for arm in ARMS for policy in POLICIES))
WINDOW = 20


class Aggregate(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Progress(Aggregate):
    matched: int = Field(ge=0, le=WINDOW)
    consecutive: int = Field(ge=0, le=WINDOW)
    state: Literal["collecting", "coverage gap", "net test failed", "stress test failed",
                   "uncertain edge", "review only"]
    lower: float | None


class Result(Aggregate):
    n: int = Field(gt=0)
    original: float
    alternative: float
    stress: float | None


class Gap(Aggregate):
    status: Literal["evidence gap", "no closed trades", "no trigger",
                    "ledger mismatch or incomplete", "missing or incomplete shadow close",
                    "missing or invalid paper close"]


class Card(Aggregate):
    days: dict[str, dict[str, Result | Gap]] = Field(max_length=367)
    progress: dict[str, Progress]

    def checked(self):
        if set(self.progress) != set(KEYS) or list(self.days) != sorted(self.days):
            raise ValueError("unexpected study")
        for day, rows in self.days.items():
            if date.fromisoformat(day).isoformat() != day or set(rows) != set(KEYS):
                raise ValueError("invalid session")
            for key, row in rows.items():
                if isinstance(row, Result) and ((row.stress is None) != (key == "QQQ volatility")):
                    raise ValueError("invalid stress")
        for key, p in self.progress.items():
            rows = [d[key] for d in list(self.days.values())[-WINDOW:]]
            if p != assess(rows, key, p.lower):
                raise ValueError("inconsistent review status")
        return self.model_dump()


def assess(rows, key, lower):
    valid = [row for row in rows if isinstance(row, Result)]
    streak = next((i for i, row in enumerate(reversed(rows)) if isinstance(row, Gap)), len(rows))
    if len(valid) < WINDOW:
        state = "coverage gap" if len(valid) < len(rows) else "collecting"
    elif key != "QQQ volatility" and round(sum(r.alternative for r in valid), 2) <= 0:
        state = "net test failed"
    elif key != "QQQ volatility" and round(sum(r.stress for r in valid), 2) <= 0:
        state = "stress test failed"
    elif lower is None or lower <= 0:
        state = "uncertain edge"
    else:
        state = "review only"
    return Progress(matched=len(valid), consecutive=streak, state=state, lower=lower)


def load():
    try:
        with FILE.open("rb") as source:
            raw = source.read(2_000_001)
    except FileNotFoundError:
        return None
    if len(raw) > 2_000_000:
        raise ValueError("oversize scorecard")
    return Card.model_validate(json.loads(raw)).checked()
