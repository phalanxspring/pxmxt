"""Account snapshots and reconciliation for research. Never infer settlement."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.analytics.portfolio import OpenPosition, OptionLeg, Portfolio
from app.analytics.portfolio_risk_report import RiskObservationState, build_portfolio_risk_report
from app.analytics.risk import assess_position_risk
from app.data.option_identity import parse_option_symbol
from app.data.options import OptionContract
from app.data.product_policy import resolve_product_policy
from app.data.providers.accounts import Inventory, read_account
from app.database.repositories.research import record, snapshots
from app.expiration_time import resolve_expiration_timing
from app.monitoring.time import normalize_utc_timestamp


_EVENT_KINDS = {
    "exercise": {"EXERCISE", "RECEIVE_AND_DELIVER"},
    "assignment": {"ASSIGNMENT", "RECEIVE_AND_DELIVER"},
    "settlement": {"SETTLEMENT", "RECEIVE_AND_DELIVER"},
    "expiration": {"EXPIRATION", "RECEIVE_AND_DELIVER"},
    "corporate_action": {"CORPORATE_ACTION", "JOURNAL", "MEMORANDUM"},
    "transfer": {"RECEIVE_AND_DELIVER", "JOURNAL"},
    "trade": {"TRADE"},
}


class Reconciliation(BaseModel):
    """Explicit operator-reviewed broker evidence. No raw account identifiers."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    symbol: str
    event: Literal["exercise", "assignment", "expiration", "settlement",
                   "corporate_action", "trade", "transfer"]
    activity_reference: str
    previous_quantity: Decimal
    current_quantity: Decimal


class AccountSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)
    inventory: Inventory
    pending_review: tuple[str, ...]
    reconciled: tuple[Reconciliation, ...] = ()
    source: Literal["schwab"] = "schwab"


def synchronize(session: Session, owner: str, alias: str, client, account_hash: str,
                *, start: datetime, as_of: datetime,
                confirmed: tuple[Reconciliation, ...] = ()) -> AccountSnapshot:
    """Trusted operator binding only. A failed fetch leaves the prior snapshot intact."""
    if session.in_transaction():
        raise ValueError("Account sync requires a clean session")
    if normalize_utc_timestamp(as_of) > datetime.now(timezone.utc):
        raise ValueError("Future account observation")
    inventory = read_account(client, account_hash, start=start, as_of=as_of)
    binding = sha256(account_hash.encode()).hexdigest()
    with session.begin():
        latest = session.scalar(snapshots(
            owner, "account", alias, datetime.max.replace(tzinfo=inventory.observed_at.tzinfo)
        ).limit(1))
        pending = {}
        accounted = set()
        before = {}
        after = {h.symbol: h.quantity for h in inventory.holdings}
        if len(after) != len(inventory.holdings):
            raise ValueError("Account symbols are ambiguous")
        if latest:
            if latest.payload["binding"] != binding or latest.observed_at > inventory.observed_at:
                raise ValueError("Account mismatch or out-of-order snapshot")
            prior = AccountSnapshot.model_validate(latest.payload["snapshot"])
            pending.update(latest.payload["pending"])
            if latest.observed_at == inventory.observed_at:
                if prior.inventory != inventory or prior.reconciled != confirmed:
                    raise ValueError("Conflicting import")
                return prior
            if inventory.history_start > prior.inventory.observed_at:
                raise ValueError("Transaction history gap")
            before = {h.symbol: h.quantity for h in prior.inventory.holdings}
            for symbol in before.keys() | after.keys():
                if before.get(symbol) != after.get(symbol):
                    pending.setdefault(symbol, [str(before.get(symbol, 0)), latest.observed_at.isoformat()])
            accounted.update(latest.payload["accounted"])
        for txn in inventory.activities:
            if txn.kind in set().union(*_EVENT_KINDS.values()) - {"TRADE"}:
                for symbol in txn.symbols or ("unattributed-event",):
                    if f"{txn.reference}:{symbol}" not in accounted:
                        pending.setdefault(symbol, [str(before.get(symbol, 0)), txn.occurred_at.isoformat()])
        activities = {a.reference: a for a in inventory.activities}
        for decision in confirmed:
            event = activities.get(decision.activity_reference)
            token = f"{decision.activity_reference}:{decision.symbol}"
            change = pending.get(decision.symbol)
            if (not event or event.status != "VALID" or decision.symbol not in event.symbols
                    or not change or token in accounted
                    or event.kind not in _EVENT_KINDS[decision.event]
                    or event.occurred_at < datetime.fromisoformat(change[1])
                    or decision.previous_quantity != Decimal(change[0])
                    or decision.current_quantity != after.get(decision.symbol, 0)):
                raise ValueError("Reconciliation lacks matching broker evidence")
            del pending[decision.symbol]
            accounted.add(token)
        result = AccountSnapshot(inventory=inventory, pending_review=tuple(sorted(pending)),
                                 reconciled=confirmed)
        record(session, owner, "account", alias, inventory.observed_at,
               {"binding": binding, "pending": pending, "accounted": sorted(accounted),
                "snapshot": result.model_dump(mode="json")})
        return result


def account_at(session, owner, alias, at):
    row = session.scalar(snapshots(owner, "account", alias, at).limit(1))
    return AccountSnapshot.model_validate(row.payload["snapshot"]) if row else None


def option_portfolio(snapshot: AccountSnapshot, contracts: dict[str, OptionContract],
                     at: datetime) -> Portfolio:
    """Require an independent contract master. Never silently drop unsupported assets."""
    at = normalize_utc_timestamp(at)
    if snapshot.pending_review:
        raise ValueError("Unreconciled holdings")
    positions = []
    for item in snapshot.inventory.holdings:
        contract = contracts.get(item.symbol)
        if item.asset != "OPTION" or contract is None or item.average_price is None:
            raise ValueError("Unsupported or incomplete holdings")
        osi = parse_option_symbol(item.symbol)
        if (contract.contract_symbol != item.symbol or contract.underlying_symbol != osi.root
                or contract.expiration != osi.expiration or contract.option_type != osi.option_type
                or Decimal(str(contract.strike)) != osi.strike):
            raise ValueError("Holding and contract master disagree")
        resolve_product_policy(contract)
        if resolve_expiration_timing(contract, evaluated_at=at).expired:
            raise ValueError("Broker expiration reconciliation required")
        side = "long" if item.quantity > 0 else "short"
        leg = OptionLeg.from_contract(contract, side=side, quantity=int(abs(item.quantity)),
                                      entry_price=float(item.average_price))
        positions.append(OpenPosition(item.symbol, f"{side}_{osi.option_type}", (leg,)))
    return Portfolio(tuple(positions))


def screen_addition(snapshot, contracts, candidate: OpenPosition, *, at, market_data,
                    limits, max_age: timedelta, opening_cost: Decimal):
    """Recompute the combined portfolio under caller-supplied deterministic limits."""
    age = normalize_utc_timestamp(at) - snapshot.inventory.observed_at
    if not timedelta(0) <= age <= max_age or limits is None:
        raise ValueError("Missing limits or stale account")
    existing = option_portfolio(snapshot, contracts, at)
    if any(leg.side == "short" for leg in candidate.legs) and len(candidate.legs) == 1:
        raise ValueError("Standalone short additions require separate risk approval")
    if any(leg.contract is None or leg.contract.contract_symbol in
           {p.position_id for p in existing.positions} for leg in candidate.legs):
        raise ValueError("Missing or overlapping candidate contracts")
    required = assess_position_risk(candidate).buying_power_requirement
    available = snapshot.inventory.buying_power
    if (required is None or available is None or not opening_cost.is_finite()
            or opening_cost < 0 or Decimal(str(required)) + opening_cost > available):
        raise ValueError("Insufficient or unknown buying power")
    report = build_portfolio_risk_report(
        Portfolio(existing.positions + (candidate,)), market_data=market_data,
        evaluated_at=at, limits=limits,
    )
    if (not report.checks or not report.has_complete_check_coverage
            or report.overall_status != "PASS"
            or any(c.effective_observation_state != RiskObservationState.QUANTIFIED
                   for c in report.checks)
            or report.portfolio_risk.unlimited_risk_positions):
        raise ValueError("Portfolio risk gate failed")
    return report
