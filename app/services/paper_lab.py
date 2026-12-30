"""Private post-close paper research. No market access or execution methods."""
from datetime import date
import json
from pathlib import Path
from typing import Literal

from pydantic import Field

from app.services.shadow_dashboard import Aggregate, ARMS

FOLDER = Path.home()/"Downloads/QQQ-scorecard/lab"


class Leg(Aggregate):
    kind: Literal["call","put"]
    strike: float = Field(gt=0)
    units: Literal[-100,100]
    iv: float = Field(gt=0,lt=10)


class Case(Aggregate):
    underlying: Literal["QQQ","NDXP"]
    style: str = Field(pattern=r"^(bull|bear|long|short)_(call|put)$")
    entered: float
    spot: float = Field(gt=0)
    minutes: float = Field(gt=0,le=390)
    risk: float = Field(gt=0,le=500)
    cash: float
    realized: float
    legs: list[Leg] = Field(min_length=1,max_length=2)


class Fill(Aggregate):
    lots: Literal[1,3,5]
    ahead: Literal[0,1]
    orders: int
    opened: int
    partial: int
    no_entry: int
    unpriced: int
    matched: int
    net: float | None
    control: float | None


class Portfolio(Aggregate):
    decisions: dict[str,dict[str,int]]
    invalid: int
    unsettled: int
    fills: list[Fill]
    cases: list[Case]


class Funnel(Aggregate):
    scans: int
    reproduced: int
    missing: int
    mismatched: int
    unavailable: int
    books: dict[str,int]
    decisions: dict[str,dict[str,int]]


class Report(Aggregate):
    day: str
    archive: bool
    screens: dict[str,Funnel]
    portfolios: dict[str,Portfolio]


def load(day):
    days = sorted((p.stem for p in FOLDER.glob("????-??-??.json")
                   if p.stem.replace("-","").isdigit()),reverse=True)[:366]
    if not days:
        return dict(days=[],report=None)
    selected = str(day) if day else days[0]
    if selected not in days:
        return dict(days=days,report=None)
    path = FOLDER/f"{date.fromisoformat(selected)}.json"
    with path.open("rb") as source:
        raw = source.read(2_000_001)
    if len(raw)>2_000_000:
        raise ValueError("oversize")
    report = Report.model_validate(json.loads(raw))
    if report.day != selected or set(report.portfolios)-set(ARMS) or set(report.screens)-{"NDX","QQQ"}:
        raise ValueError("invalid report")
    return dict(days=days,report=report.model_dump())
