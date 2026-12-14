"""Owner-scoped, simulated fill-or-kill verticals. No broker order interface."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Callable, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import get_opportunity_discovery_factory
from app.api.routes.opportunities import _discovery_slot, _validated
from app.api.routes.research import Database, Owner
from app.database.models import ResearchSnapshot
from app.database.repositories.research import record, snapshots
from app.market_calendar import MarketCalendar, is_market_open
from app.market_time import exchange_date
from app.schemas.opportunities import OpportunityDiscoveryResponse
from app.schemas.opportunity_requests import OpportunityDiscoveryRequest

router = APIRouter(prefix="/api/v1/paper", tags=["paper"])
Factory = Annotated[Callable, Depends(get_opportunity_discovery_factory)]


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    symbol: str = Field(pattern=r"^[A-Z][A-Z0-9.-]{0,14}$")
    strategy: Literal["bull_call", "bear_call", "bull_put", "bear_put"]
    expiration: date
    long_contract: str = Field(min_length=1, max_length=64)
    short_contract: str = Field(min_length=1, max_length=64)
    quantity: int = Field(strict=True, ge=1, le=10)


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["confirm_paper_fill"]


def clock():
    return datetime.now(timezone.utc)


def price(ticket, factory):
    now = clock()
    days = (ticket.expiration - exchange_date(now)).days
    if not 0 <= days <= 365 or not is_market_open(MarketCalendar.NYSE, now):
        raise HTTPException(409, "Paper session closed or invalid expiry")
    config = OpportunityDiscoveryRequest(
        strategies=(ticket.strategy,), quantity=ticket.quantity, min_dte=days, max_dte=days,
        limit=100, max_quote_age_seconds=15, commission_per_contract_per_leg=0.65,
    ).to_config()
    with _discovery_slot(factory) as service:
        result = _validated(service.discover(ticket.symbol, config=config),
                            config, OpportunityDiscoveryResponse)
    now = clock()
    observation = result.quality.underlying_observation
    if (result.symbol != ticket.symbol or observation.is_delayed is not False
            or not is_market_open(MarketCalendar.NYSE, now)):
        raise HTTPException(409, "Unverified market observation")
    for item in result.opportunities:
        leg = item.opportunity
        buy, sell = leg.long_quote, leg.short_quote
        if (leg.strategy, leg.expiration, buy.contract.contract_symbol, sell.contract.contract_symbol) != (
                ticket.strategy, ticket.expiration, ticket.long_contract, ticket.short_contract):
            continue
        times = (observation.observed_at, result.chain_as_of, result.evaluated_at,
                 buy.quote_timestamp, sell.quote_timestamp)
        if any(not timedelta(0) <= now - t <= timedelta(seconds=15) for t in times):
            raise HTTPException(409, "Stale market evidence")
        if (min(buy.ask_size, sell.bid_size) < ticket.quantity or min(buy.ask, sell.bid) <= 0
                or any(q.contract.multiplier != 100 or q.contract.underlying_symbol != ticket.symbol
                       for q in (buy, sell))):
            raise HTTPException(409, "Insufficient displayed liquidity or unsupported contract")
        credit = Decimal(str(sell.bid)) - Decimal(str(buy.ask))
        if not credit or (credit > 0) != (ticket.strategy in ("bull_put", "bear_call")):
            raise HTTPException(409, "Inconsistent premium")
        return dict(net_credit=str(credit), max_loss=leg.economics.net_max_loss,
                    opening_fees=leg.commission_cost, buy_ask=buy.ask, sell_bid=sell.bid,
                    long_bid=buy.bid, short_ask=sell.ask, long_strike=buy.contract.strike, short_strike=sell.contract.strike,
                    oldest_observation=min(times).isoformat(), evaluated_at=now.isoformat())
    raise HTTPException(409, "No eligible match under paper policy")


@router.post("/preview")
def preview(ticket: Ticket, owner: Owner, session: Database, factory: Factory):
    return create_preview(ticket,owner,session,factory)


def create_preview(ticket,owner,session,factory,limit_cents=None):
    quote = price(ticket, factory)
    if limit_cents is not None:
        direction = 1 if ticket.strategy in ("bull_put","bear_call") else -1
        if Decimal(quote["net_credit"])*100 < direction*limit_cents:
            raise HTTPException(409,"Paper market outside limit")
    at = clock()
    key = str(uuid4())
    payload = dict(id=key, ticket=ticket.model_dump(mode="json"), quote=quote,
                   expires_at=(at + timedelta(seconds=30)).isoformat(), mode="paper")
    if limit_cents is not None:
        payload["limit_cents"] = limit_cents
    record(session, owner, "paper_preview", key, at, payload)
    session.commit()
    return payload


@router.post("/orders/{order_id}")
def execute(order_id: UUID, confirmation: Confirmation, owner: Owner, session: Database, factory: Factory):
    key = str(order_id)
    now = clock()
    prior = session.scalar(snapshots(owner, "paper_order", key, now).limit(1))
    if prior:
        return prior.payload
    row = session.scalar(snapshots(owner, "paper_preview", key, now).limit(1))
    if row is None:
        raise HTTPException(404, "No paper preview")
    payload, created = row.payload, row.observed_at
    expiry = datetime.fromisoformat(payload["expires_at"])
    if now >= expiry:
        raise HTTPException(409, "Preview expired")
    ticket = Ticket.model_validate(payload["ticket"])
    session.rollback()  # Release the read transaction before provider I/O.
    fresh = price(ticket, factory)
    at = clock()
    if not created <= at < expiry:
        raise HTTPException(409, "Preview expired")
    old = payload["quote"]
    if any(old[k] != fresh[k] for k in ("long_strike", "short_strike")):
        raise HTTPException(409, "Contract identity changed")
    filled = (Decimal(fresh["net_credit"]) >= Decimal(old["net_credit"])
              and fresh["max_loss"] <= old["max_loss"])
    receipt = dict(**payload, state="simulated_fill" if filled else "cancelled",
                   final_quote=fresh, processed_at=at.isoformat(),
                   fill_credit=fresh["net_credit"] if filled else None)
    # One immutable receipt per preview, even when confirmations race.
    session.add(ResearchSnapshot(owner=owner, kind="paper_order", series=key,
                                 observed_at=created, payload=receipt))
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        winner = session.scalar(snapshots(owner, "paper_order", key, at).limit(1))
        if winner is None:
            raise
        return winner.payload
    return receipt


@router.get("/orders")
def orders(owner: Owner, session: Database, fills_only: bool = False,
           offset: int = Query(0, ge=0, le=1_000_000)):
    query = select(ResearchSnapshot).where(
        ResearchSnapshot.owner == owner, ResearchSnapshot.kind == "paper_order"
    )
    if fills_only:
        query = query.where(ResearchSnapshot.payload["state"].as_string() == "simulated_fill")
    rows = session.scalars(query.order_by(ResearchSnapshot.id.desc()).offset(offset).limit(20))
    return [row.payload for row in rows]
