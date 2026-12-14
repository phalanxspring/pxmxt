"""Local-only, synthetic option comparison. Never mount this in the production app."""
import asyncio
import os
from pathlib import Path
from time import monotonic
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.routes.dashboard import HEADERS
from app.database.models import ResearchSnapshot
from app.schemas.opportunities import OpportunityDiscoveryResponse
from app.schemas.opportunity_requests import OpportunityDiscoveryRequest
from app.services.assessments import assess
from app.services.opportunity_discovery import MarketDataService, OpportunityDiscoveryService
from tests.test_discovery_intraday import intraday_chain
from tests.test_single_discovery import AT

ROOT = Path(__file__).parent
MODEL = "qwen/qwen3-14b"
GROUPS = {
    "income": ("bull_put", "bear_call"),
    "debit": ("bull_call", "bear_put"),
    "bullish": ("bull_call", "bull_put"),
    "bearish": ("bear_call", "bear_put"),
}
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
busy = asyncio.Lock()


class Study(BaseModel):
    model_config = ConfigDict(extra="forbid")
    group: Literal["income", "debit", "bullish", "bearish"]
    days: Literal[0, 7, 28]
    profile: Literal["high_probability_income", "maximum_expected_value", "balanced"]


class Fixture:
    def __init__(self, days):
        self.days = days

    def get_option_chain(self, *args, **kwargs):
        return intraday_chain(AT, self.days)


async def compare(study):
    config = OpportunityDiscoveryRequest(
        strategies=GROUPS[study.group], profile=study.profile,
        min_dte=study.days, max_dte=study.days,
        research_mode=True, minimum_probability_of_profit=0, maximum_loss=5000,
    ).to_config()
    service = OpportunityDiscoveryService(MarketDataService(Fixture(study.days)))
    result = OpportunityDiscoveryResponse.model_validate(service.discover("SPY", config=config, now=AT))
    engine = create_engine("sqlite://")
    try:
        ResearchSnapshot.__table__.create(engine)
        with Session(engine) as session:
            start = monotonic()
            report = await assess(session, "0"*64, "lab", result, at=AT, model=MODEL,
                                  endpoint=os.getenv("LAB_LLM_URL", "http://127.0.0.1:1234/v1"))
            return {"report": report, "seconds": round(monotonic()-start, 2),
                    "expiration": result.opportunities[0].opportunity.expiration if result.opportunities else None}
    finally:
        engine.dispose()


@app.post("/compare")
async def run(study: Study, request: Request):
    if (request.headers.get("origin") != str(request.base_url).rstrip("/")
            or request.headers.get("x-lab") != "compare"):
        raise HTTPException(403)
    if busy.locked():
        raise HTTPException(429)
    async with busy:
        return await compare(study)


@app.get("/")
def index():
    return FileResponse(ROOT / "lab.html", headers=HEADERS)


@app.get("/{name}")
def asset(name: str):
    if name not in ("lab.js", "lab.css"):
        raise HTTPException(404)
    return FileResponse(ROOT / name, headers=HEADERS)
