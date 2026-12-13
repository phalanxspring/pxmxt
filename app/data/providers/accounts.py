"""Read-only Schwab account ingestion through an injected client."""

from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.data.option_identity import parse_option_symbol
from app.monitoring.time import normalize_utc_timestamp


class AccountDataError(ValueError):
    """The broker did not supply a usable complete inventory."""


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class Holding(Record):
    symbol: str = Field(min_length=1, max_length=64)
    asset: str = Field(min_length=1, max_length=32)
    quantity: Decimal
    average_price: Decimal | None
    market_value: Decimal | None
    unrealized_pnl: Decimal | None


class Activity(Record):
    reference: str
    occurred_at: datetime
    kind: str
    status: str
    symbols: tuple[str, ...]
    cash_flow: Decimal | None
    realized_pnl: Decimal | None


class Inventory(Record):
    version: Literal[1] = 1
    observed_at: datetime
    history_start: datetime
    liquidation_value: Decimal
    cash: Decimal | None
    buying_power: Decimal | None
    maintenance_requirement: Decimal | None
    holdings: tuple[Holding, ...]
    activities: tuple[Activity, ...]


def amount(value, *, required=False):
    if value is None and not required:
        return None
    if isinstance(value, bool):
        raise AccountDataError("Invalid numeric value")
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise AccountDataError("Invalid numeric value") from None
    if not number.is_finite() or abs(number) > Decimal("1e18"):
        raise AccountDataError("Invalid numeric range")
    return number


def holding(raw):
    instrument = raw["instrument"]
    symbol, asset = instrument["symbol"], instrument["assetType"]
    long = amount(raw.get("longQuantity"), required=True)
    short = amount(raw.get("shortQuantity"), required=True)
    if min(long, short) < 0 or bool(long) == bool(short):
        raise AccountDataError("Ambiguous position")
    if asset == "OPTION":
        parsed = parse_option_symbol(symbol)
        if parsed.root != instrument.get("underlyingSymbol") or (long + short) % 1:
            raise AccountDataError("Option identity or quantity mismatch")
    side = "long" if long else "short"
    return Holding(
        symbol=symbol, asset=asset, quantity=long-short,
        average_price=amount(raw.get("averagePrice")),
        market_value=amount(raw.get("marketValue")),
        unrealized_pnl=amount(raw.get(side + "OpenProfitLoss")),
    )


def activity(raw):
    # Broker cash movements are not realized trading profits.
    ref = raw["activityId"]
    if type(ref) not in (str, int) or not str(ref).strip():
        raise AccountDataError("Missing transaction identity")
    return Activity(
        reference=sha256(str(ref).encode()).hexdigest(),
        occurred_at=normalize_utc_timestamp(datetime.fromisoformat(raw["time"])),
        kind=raw["type"], status=raw["status"],
        symbols=tuple(x["instrument"]["symbol"] for x in raw.get("transferItems", [])
                      if x.get("instrument", {}).get("symbol")),
        cash_flow=amount(raw.get("netAmount")),
        realized_pnl=amount(raw.get("realizedProfitLoss")),
    )


def read_account(client, account_hash: str, *, start: datetime, as_of: datetime) -> Inventory:
    """No OAuth construction, order methods, raw responses or account IDs in storage."""
    start, as_of = map(normalize_utc_timestamp, (start, as_of))
    if not timedelta(0) < as_of - start <= timedelta(days=365):
        raise AccountDataError("Invalid transaction interval")
    if not isinstance(account_hash, str) or not account_hash.isalnum():
        raise AccountDataError("Invalid account reference")
    try:
        balances = client.get_account(account_hash, fields=[client.Account.Fields.POSITIONS])
        balances.raise_for_status()
        account = balances.json()["securitiesAccount"]
        positions = account["positions"]
        current = account["currentBalances"]
        history = client.get_transactions(account_hash, start_date=start, end_date=as_of)
        history.raise_for_status()
        rows = history.json()
        if (not isinstance(positions, list) or len(positions) > 2000
                or not isinstance(rows, list) or len(rows) > 5000):
            raise AccountDataError("Unsupported account size")
        holdings = tuple(holding(row) for row in positions)
        activities = tuple(sorted(map(activity, rows), key=lambda x: x.occurred_at))
        if (len({(x.asset, x.symbol) for x in holdings}) != len(holdings)
                or len({x.reference for x in activities}) != len(activities)
                or any(not start <= x.occurred_at <= as_of for x in activities)):
            raise AccountDataError("Invalid or duplicate inventory")
        return Inventory(
            observed_at=as_of, history_start=start, holdings=holdings, activities=activities,
            liquidation_value=amount(current["liquidationValue"], required=True),
            cash=amount(current.get("cashBalance")),
            buying_power=amount(current.get("buyingPower")),
            maintenance_requirement=amount(current.get("maintenanceRequirement")),
        )
    except Exception:
        raise AccountDataError("Broker account snapshot unavailable or inconsistent") from None
