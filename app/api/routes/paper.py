"""Owner-scoped, simulated verticals. No broker order interface."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Callable, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import aliased
from sqlalchemy.exc import IntegrityError

from app.services import paper_worker
from app.api.dependencies import get_opportunity_discovery_factory
from app.api.routes.opportunities import _discovery_slot, _validated
from app.api.routes.research import Database, Owner
from app.database.models import ResearchSnapshot
from app.database.repositories.research import record, snapshots
from app.market_calendar import MarketCalendar, get_market_session, is_market_open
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


def price(ticket, factory, *, research=False):
    now = clock()
    days = (ticket.expiration - exchange_date(now)).days
    if not 0 <= days <= 365 or not is_market_open(MarketCalendar.NYSE, now):
        raise HTTPException(409, "Paper session closed or invalid expiry")
    config = OpportunityDiscoveryRequest(
        strategies=(ticket.strategy,), quantity=ticket.quantity, min_dte=days, max_dte=days,
        research_mode=research,
        limit=100, max_quote_age_seconds=15, commission_per_contract_per_leg=0.65,
    ).to_config()
    with _discovery_slot(factory) as service:
        result = _validated(service.discover(ticket.symbol, config=config,
                            requested_pair=(ticket.long_contract,ticket.short_contract)),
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
        if not leg.economics.positive_profit_possible:
            raise HTTPException(409,"Paper policy: no_positive_profit")
        return dict(net_credit=str(credit), max_loss=leg.economics.net_max_loss,
                    expected_net_pnl=leg.expected_net_pnl,
                    opening_fees=leg.commission_cost, buy_ask=buy.ask, sell_bid=sell.bid,
                    long_bid=buy.bid, short_ask=sell.ask, long_strike=buy.contract.strike, short_strike=sell.contract.strike,
                    oldest_observation=min(times).isoformat(), evaluated_at=now.isoformat())
    if result.ranking_diagnostics and result.candidate_count==1:
        for rejected in result.ranking_diagnostics.rejection_counts:
            if rejected.count:
                raise HTTPException(409,"Paper policy: "+rejected.reason.value)
    raise HTTPException(409, "No eligible match under paper policy")


@router.post("/preview")
def preview(ticket: Ticket, owner: Owner, session: Database, factory: Factory):
    return create_preview(ticket,owner,session,factory)


def create_preview(ticket,owner,session,factory,limit_cents=None, day=False, market_order=False, work_until_close=False):
    if market_order and (day or limit_cents is not None):
        raise HTTPException(422,"Conflicting paper terms")
    quote = price(ticket, factory, research=day or market_order)
    if limit_cents is not None:
        direction = 1 if ticket.strategy in ("bull_put","bear_call") else -1
        if day:
            width = abs(Decimal(str(quote["long_strike"]))-Decimal(str(quote["short_strike"])))
            limit = Decimal(direction*limit_cents)/100
            risk = (width if direction == 1 else Decimal(0))-limit
            maximum = risk*100*ticket.quantity + Decimal(str(quote["opening_fees"]))
            if abs(limit) >= width or maximum > Decimal(str(OpportunityDiscoveryRequest().maximum_loss)):
                raise HTTPException(409, "Invalid spread limit or risk")
        elif Decimal(quote["net_credit"])*100 < direction*limit_cents:
            raise HTTPException(409,"Paper market outside limit")
    at = clock()
    key = str(uuid4())
    payload = dict(id=key, ticket=ticket.model_dump(mode="json"), quote=quote,
                   expires_at=(at + timedelta(seconds=30)).isoformat(), mode="paper")
    if (day or market_order) and quote["expected_net_pnl"]<=0:
        payload["research_only"] = True
    if market_order:
        payload["order_type"] = "market"
    if limit_cents is not None:
        payload["limit_cents"] = limit_cents
    if day or (market_order and work_until_close):
        market = get_market_session(MarketCalendar.NYSE, exchange_date(at))
        if not market or not market.market_open <= at < market.market_close:
            raise HTTPException(409, "Market closed")
        payload.update(day=True, day_end=market.market_close.isoformat())
        if day:
            payload.update(limit_credit=str(limit), limit_loss=float(maximum))
    record(session, owner, "paper_preview", key, at, payload)
    session.commit()
    return payload


@router.post("/orders/{order_id}")
def execute(order_id: UUID, confirmation: Confirmation, owner: Owner, session: Database, factory: Factory):
    return confirm(order_id,owner,session,factory,research=False)


def confirm(order_id,owner,session,factory,*,research):
    key = str(order_id)
    now = clock()
    prior = session.scalar(snapshots(owner, "paper_order", key, now).limit(1))
    if prior:
        return prior.payload
    working = session.scalar(snapshots(owner, "paper_working", key, now).limit(1))
    if working:
        return working_view(working.payload, now, owner)
    row = session.scalar(snapshots(owner, "paper_preview", key, now).limit(1))
    if row is None:
        raise HTTPException(404, "No paper preview")
    payload, created = row.payload, row.observed_at
    expiry = datetime.fromisoformat(payload["expires_at"])
    if now >= expiry:
        raise HTTPException(409, "Preview expired")
    if bool(payload.get("research_only"))!=research:
        raise HTTPException(409,"Research confirmation mismatch")
    ticket = Ticket.model_validate(payload["ticket"])
    if payload.get("day"):
        if now >= datetime.fromisoformat(payload["day_end"]):
            raise HTTPException(409, "Market closed")
        pending = dict(payload, state="working", processed_at=now.isoformat(), fill_credit=None)
        session.add(ResearchSnapshot(owner=owner, kind="paper_working", series=key,
                                     observed_at=created, payload=pending))
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
        return revisit(owner, session, key, factory)
    session.rollback()  # Release the read transaction before provider I/O.
    fresh = price(ticket, factory, research=research)
    at = clock()
    if not created <= at < expiry:
        raise HTTPException(409, "Preview expired")
    old = payload["quote"]
    if any(old[k] != fresh[k] for k in ("long_strike", "short_strike")):
        raise HTTPException(409, "Contract identity changed")
    if payload.get("order_type")=="market":
        # Repricing has already checked both executable sides, size and all
        # paper-policy gates. The displayed preview is not a price guarantee.
        if not 0 < fresh["max_loss"] <= OpportunityDiscoveryRequest().maximum_loss:
            raise HTTPException(409,"Paper policy: excessive_maximum_loss")
        filled = True
    else:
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


def working_view(payload, now, owner=None):
    if now >= datetime.fromisoformat(payload["day_end"]):
        return dict(payload, state="expired")
    reason = paper_worker.reason(owner,payload["id"])
    return dict(payload, waiting_reason=reason) if reason else payload


def outstanding(owner):
    terminal = aliased(ResearchSnapshot)
    return select(ResearchSnapshot).where(
        ResearchSnapshot.owner == owner, ResearchSnapshot.kind == "paper_working",
        ~select(terminal.id).where(terminal.owner == owner, terminal.kind == "paper_order",
                                   terminal.series == ResearchSnapshot.series).exists())


def revisit(owner, session, key, factory, cancel=False):
    now = clock()
    prior = session.scalar(snapshots(owner, "paper_order", key, now).limit(1))
    if prior:
        return prior.payload
    row = session.scalar(snapshots(owner, "paper_working", key, now).limit(1))
    if not row:
        raise HTTPException(404)
    payload, created = row.payload, row.observed_at
    session.rollback()
    end = datetime.fromisoformat(payload["day_end"])
    state, fresh = "cancelled", None
    if now >= end:
        return working_view(payload, now)
    def wait(reason):
        paper_worker.checked(owner,key,reason)
        return working_view(payload,clock(),owner)

    if not cancel:
        try:
            fresh = price(Ticket.model_validate(payload["ticket"]), factory, research=bool(payload.get("research_only")))
        except HTTPException as exc:
            if exc.status_code==409 and isinstance(exc.detail,str):
                return wait(exc.detail)
            return wait(paper_worker.ERROR)
        except Exception:
            return wait(paper_worker.ERROR)
        if any(fresh[k] != payload["quote"][k] for k in ("long_strike", "short_strike")):
            return wait("Contract identity changed")
        if not 0 < fresh["max_loss"] <= OpportunityDiscoveryRequest().maximum_loss:
            return wait("Paper policy: excessive_maximum_loss")
        if payload.get("order_type") != "market":
            if (Decimal(fresh["net_credit"]) < Decimal(payload["limit_credit"])
                    or fresh["max_loss"] > payload["limit_loss"] + 1e-8):
                return wait("Outside limit")
        state = "simulated_fill"
    at = clock()
    if at >= end:
        return working_view(payload, at)
    receipt = dict(payload, state=state, processed_at=at.isoformat(), final_quote=fresh,
                   fill_credit=fresh["net_credit"] if fresh else None)
    session.add(ResearchSnapshot(owner=owner, kind="paper_order", series=key,
                                 observed_at=created, payload=receipt))
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        return session.scalar(snapshots(owner, "paper_order", key, clock()).limit(1)).payload
    return receipt


@router.get("/working")
def working_orders(owner: Owner, session: Database, offset: int = Query(0, ge=0, le=1000000)):
    now = clock()
    rows = session.scalars(outstanding(owner).order_by(ResearchSnapshot.id.desc()).offset(offset).limit(20))
    return [working_view(row.payload, now, owner) for row in rows]


def outcome_id(owner, series, now):
    report = aliased(ResearchSnapshot)
    return select(report.id).where(
        report.owner == owner, report.kind == "paper_outcome",
        report.series == series, report.observed_at <= now,
    ).order_by(report.observed_at.desc()).limit(1).correlate(ResearchSnapshot)


@router.get("/orders")
def orders(owner: Owner, session: Database, fills_only: bool = False,
           offset: int = Query(0, ge=0, le=1_000_000), active_only: bool = False,
           reported_only: bool = False):
    if active_only and reported_only:
        raise HTTPException(422)
    fills_only = fills_only or active_only or reported_only
    kinds = ResearchSnapshot.kind == "paper_order"
    if not fills_only:
        pending = outstanding(owner).with_only_columns(ResearchSnapshot.id).correlate(None)
        kinds = kinds | ResearchSnapshot.id.in_(pending)
    outcome = aliased(ResearchSnapshot)
    now = clock()
    linked = outcome_id(owner, ResearchSnapshot.series, now).scalar_subquery()
    query = select(ResearchSnapshot, outcome.payload).outerjoin(
        outcome, (ResearchSnapshot.kind == "paper_order") &
        (ResearchSnapshot.payload["state"].as_string() == "manual_fill") &
        (outcome.id == linked)
    ).where(ResearchSnapshot.owner == owner, kinds)
    if active_only:
        query = query.where(outcome.id.is_(None))
    if reported_only:
        query = query.where(outcome.id.is_not(None))
    if fills_only:
        query = query.where(ResearchSnapshot.payload["state"].as_string().in_(("simulated_fill", "manual_fill")))
    rows = session.execute(query.order_by(ResearchSnapshot.id.desc()).offset(offset).limit(20))
    return [working_view(row.payload, now, owner) if row.kind == "paper_working" else
            dict(row.payload, outcome=result) if result else row.payload
            for row, result in rows]


def match_scanned_chain(owner, chain):
    """Reuse an authenticated live scan. The adapter cannot request broker data."""
    from app.database.connection import SessionLocal
    from app.services.opportunity_discovery import OpportunityDiscoveryService

    class Snapshot:
        def get_option_chain(self, symbol, **kwargs):
            if symbol != chain.underlying_symbol:
                raise HTTPException(409)
            return chain.model_copy(update={"ingestion_report": None, "contracts": [
                q for q in chain.contracts
                if kwargs["from_date"] <= q.contract.expiration <= kwargs["to_date"]
                and kwargs.get("option_type") in (None, q.contract.option_type)]})

    with SessionLocal() as db:
        orders = db.scalars(outstanding(owner).where(
            ResearchSnapshot.payload["ticket"]["symbol"].as_string() == chain.underlying_symbol,
            ResearchSnapshot.payload["day_end"].as_string() > clock().isoformat(),
            ResearchSnapshot.payload["ticket"]["expiration"].as_string().in_(
                {q.contract.expiration.isoformat() for q in chain.contracts}),
        ).order_by(ResearchSnapshot.id).limit(8)).all()
        contracts = {q.contract.contract_symbol for q in chain.contracts}
        keys = [r.series for r in orders if
                {r.payload["ticket"][side] for side in ("long_contract","short_contract")} <= contracts and
                datetime.fromisoformat(r.payload["processed_at"]) < chain.as_of]
        db.rollback()
        for key in keys:
            receipt = revisit(owner, db, key, lambda: OpportunityDiscoveryService(Snapshot()))
            if receipt["state"] == "simulated_fill":
                break  # Never reuse the same displayed liquidity for another order in this pass.


@router.get("/returns")
def running_returns(owner: Owner, session: Database, start: date, end: date):
    from app.services.paper_returns import report
    if end < start or (end-start).days > 365:
        raise HTTPException(422, "Choose up to 366 calendar days")
    return report(session,owner,start,end,clock())
