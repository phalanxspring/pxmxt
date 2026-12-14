"""Offline, research-only annotations of trusted discovery results."""

import asyncio
import json
from datetime import datetime, timedelta
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.analytics.context import MarketContext
from app.database.repositories.research import record, snapshots
from app.market_calendar import MarketCalendar, get_market_session
from app.monitoring.time import normalize_utc_timestamp
from app.schemas.opportunities import OpportunityDiscoveryResponse, SingleDiscoveryResponse


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)
    rank: int = Field(gt=0)
    strategy: str
    contracts: tuple[str, ...]
    net_pop: float = Field(ge=0, le=1)
    expected_net_pnl: float
    maximum_loss: float = Field(gt=0)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    highlight: Literal["net_pop", "expected_net_pnl", "maximum_loss"]


class Assessment(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    symbol: str
    as_of: datetime
    chain_as_of: datetime
    evidence: tuple[Evidence, ...]
    regime: str | None
    event_count: int | None
    research_mode: bool
    status: Literal["disabled", "fallback", "selected", "insufficient_evidence"]
    model: str | None
    highlight: str | None
    explanation: str
    agrees_with_default: bool | None
    portfolio_review: Literal["required"] = "required"
    execution_allowed: Literal[False] = False


async def _select(model, evidence, regime, *, endpoint="http://127.0.0.1:1234/v1"):
    request = dict(model=model, temperature=0, max_tokens=64, response_format={
        "type": "json_schema", "json_schema": {
            "name": "metric", "strict": True, "schema": Selection.model_json_schema(),
        },
    }, messages=[
        dict(role="system", content="Choose the most informative metric for comparing these synthetic or archived options. "
             "Consider dispersion and downside. Return JSON with only key "
             "highlight and value net_pop, maximum_loss or expected_net_pnl. /no_think"),
        dict(role="user", content=json.dumps((regime, [
            e.model_dump(exclude={"contracts"}) for e in evidence
        ]))),
    ])
    return await _completion(endpoint, request)


async def _completion(endpoint, request):
    from app.services.inference_stats import measured
    from app.services.model_scheduler import scheduler, model_for
    name=request.get("response_format",{}).get("json_schema",{}).get("name","other")
    async with scheduler.reserve(name):
        payload=dict(request,model=model_for(name,request["model"]))
        return await measured(_send,endpoint,payload)


async def _send(endpoint, request):
    """Bounded transport shared by offline evidence and live comparisons."""
    from ipaddress import ip_address, ip_network
    from urllib.parse import urlsplit

    host = ip_address(urlsplit(endpoint).hostname)
    if (not any(host in ip_network(net) for net in (
            "127.0.0.0/8", "10.0.0.0/8", "192.168.0.0/16", "172.16.0.0/12"))
            or endpoint != f"http://{host}:1234/v1"):
        raise ValueError("Expected private inference endpoint")
    # Live comparisons can also include bounded public headlines as untrusted data.
    async with httpx.AsyncClient(trust_env=False, timeout=12 if request.get("max_tokens",0)>80 else 3) as client:
        async with client.stream("POST", endpoint + "/chat/completions",
                                 json=request, headers={"Accept-Encoding": "identity"}) as reply:
            reply.raise_for_status()
            data = bytearray()
            async for chunk in reply.aiter_raw():
                if len(data) + len(chunk) > 16384:
                    raise ValueError("Oversized inference")
                data.extend(chunk)
    return json.loads(data)


def _evidence(rank, item):
    spread = getattr(item, "opportunity", None)
    leg = spread or item
    contracts = ((spread.long_quote.contract.contract_symbol,
                  spread.short_quote.contract.contract_symbol)
                 if spread else (leg.contract_symbol,))
    return Evidence(rank=rank, strategy=leg.strategy, contracts=contracts,
                    net_pop=leg.net_probability_of_profit,
                    expected_net_pnl=leg.expected_net_pnl,
                    maximum_loss=spread.economics.net_max_loss if spread else leg.maximum_loss)


async def assess(session, owner, run, discovery, *, at, model=None, endpoint="http://127.0.0.1:1234/v1"):
    """Trusted offline caller supplies discovery and owns the transaction."""
    if type(discovery) not in (OpportunityDiscoveryResponse, SingleDiscoveryResponse):
        raise ValueError("Expected server discovery")
    result = type(discovery).model_validate(discovery.model_dump(mode="json"))
    at = normalize_utc_timestamp(at)
    stamp = normalize_utc_timestamp(result.chain_as_of)
    evaluated = normalize_utc_timestamp(result.evaluated_at)
    market = get_market_session(MarketCalendar.NYSE, at.date())
    if not (stamp <= evaluated <= at <= stamp + timedelta(seconds=60)
            and market and market.market_open <= stamp and at < market.market_close):
        raise ValueError("Outside assessment window")
    if result.symbol != result.quality.underlying_observation.symbol:
        raise ValueError("Inconsistent underlying")
    items = result.opportunities[:10]
    if any(getattr(x, "opportunity", x).expiration < at.date() for x in items):
        raise ValueError("Expired evidence")
    evidence = tuple(_evidence(i, x) for i, x in enumerate(items, 1))
    row = session.scalar(snapshots(owner, "context", result.symbol, at).limit(1))
    context = MarketContext.model_validate(row.payload) if row else None
    if context and (context.symbol != result.symbol or not stamp <= context.as_of <= at):
        context = None
    regime = context.regime if context else None
    metric = "maximum_loss"
    status = "disabled"
    agreement = None
    if not evidence:
        status = "insufficient_evidence"
        metric = None
        explanation = "No eligible candidates returned."
    else:
        if model:
            try:
                output = await asyncio.wait_for(_select(model, evidence, regime, endpoint=endpoint), timeout=5)
                metric = Selection.model_validate_json(output).highlight
                agreement = metric == "maximum_loss"
                status = "selected"
            except (httpx.HTTPError, TimeoutError, ValueError, TypeError, LookupError, RecursionError):
                status = "fallback"
        label = {"net_pop": "modeled net probability of profit",
                 "maximum_loss": "modeled maximum loss",
                 "expected_net_pnl": "expected net P&L"}[metric]
        explanation = f"Discovery order by {result.profile.value}, comparing {label}. " + ", ".join(
            f"#{e.rank} {e.strategy} {getattr(e, metric):.6g}" for e in evidence
        )
    report = Assessment(symbol=result.symbol, as_of=at, chain_as_of=stamp,
                        evidence=evidence, regime=regime, model=model,
                        event_count=len(context.events) if context and context.events is not None else None,
                        research_mode=result.applied_policy.research_mode,
                        status=status, highlight=metric, explanation=explanation,
                        agrees_with_default=agreement)
    record(session, owner, "assessment", run, at, report.model_dump(mode="json"))
    return report
