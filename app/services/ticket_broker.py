"""Owner-only Schwab observations. No execution interface."""
from collections import OrderedDict
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
from threading import Lock
import time

from app.data.providers.schwab_concurrency import schwab_request_lock

HOME = Path.home() / ".config/pxmxt-paper"
_SECRET = secrets.token_bytes(32)
_lock = Lock()
_refs = OrderedDict()


def authorized(owner):
    try:
        return hmac.compare_digest((HOME / "ticket-owner").read_text().strip(), owner)
    except OSError:
        return False


def pair(owner, code):
    """Only the local OS owner can provision the one-use pairing secret."""
    with _lock:
        path = HOME / "ticket-pairing"
        bound = HOME / "ticket-owner"
        if bound.exists() or not path.is_file() or not re.fullmatch("[a-f0-9]{32}", code):
            return False
        if not 0 <= time.time()-path.stat().st_mtime < 86400:
            return False
        if not hmac.compare_digest(path.read_text().strip(), code):
            return False
        with os.fdopen(os.open(bound, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(owner)
        path.unlink()
        return True


def register(owner, result, deadline):
    """Opaque short-lived handles for server-ranked contracts only."""
    tokens = []
    with _lock:
        for item in result.opportunities[:25]:
            leg = getattr(item, "opportunity", item)
            vertical = hasattr(leg, "long_quote")
            if vertical:
                names = (leg.long_quote.contract.contract_symbol, leg.short_quote.contract.contract_symbol)
                width = abs(leg.long_quote.contract.strike-leg.short_quote.contract.strike)
            else:
                names, width = (leg.contract_symbol,), None
            token = secrets.token_hex(16)
            tokens.append(token)
            _refs[token] = owner, deadline, leg.strategy, names, width
            if len(_refs) > 2048:
                _refs.popitem(last=False)
    return tokens


class AccountAccessDenied(Exception):
    """No raw response, URL, credential or identifier crosses the API boundary."""


class Expired(Exception):
    pass


def build_preview(owner, draft):
    with _lock:
        ref = _refs.get(draft["ref"])
    if not ref or ref[0] != owner or ref[1] <= time.time():
        raise Expired()
    _, _, strategy, names, width = ref
    vertical = len(names) == 2
    if vertical and draft["cents"] >= round(width*100):
        raise Expired()
    credit = strategy in ("bull_put", "bear_call")
    kind = ("NET_CREDIT" if credit else "NET_DEBIT") if vertical else "LIMIT"
    payload = dict(orderType=kind, session="NORMAL", duration=draft["duration"],
                   price=format(Decimal(draft["cents"])/100, ".2f"),
                   orderStrategyType="SINGLE", orderLegCollection=[])
    if vertical:
        payload["complexOrderStrategyType"] = "VERTICAL"
    for index, symbol in enumerate(names):
        sell = index == 1 or strategy.startswith("short_")
        payload["orderLegCollection"].append(dict(
            instruction="SELL_TO_OPEN" if sell else "BUY_TO_OPEN", quantity=draft["quantity"],
            instrument=dict(assetType="OPTION", symbol=symbol)))
    return payload


def amount(value):
    if value is None:
        return None
    if type(value) not in (str, float, int):
        raise ValueError()
    number = Decimal(str(value))
    if not number.is_finite() or abs(number) > 10**15:
        raise ValueError()
    return float(number)


def charges(raw, kind):
    entries = (raw.get(kind) or {}).get(kind+"Legs")
    if not entries:
        return None
    values = []
    for leg in entries:
        items = leg.get(kind+"Values")
        if not items:
            return None
        for entry in items:
            value = amount(entry.get("value"))
            if value is None:
                return None
            values.append(Decimal(str(value)))
    return amount(str(sum(values)))


def projection(raw):
    check = raw.get("orderValidationResult") or {}
    if check.get("rejects"):
        return {"status": "rejected"}
    strategy = raw.get("orderStrategy") or {}
    balance = strategy.get("orderBalance") or {}
    fees = raw.get("commissionAndFee") or {}
    commission = amount(balance.get("projectedCommission"))
    if commission is None:
        commission = charges(fees, "commission")
    flagged = any(check.get(k) for k in ("alerts", "reviews", "warns"))
    return dict(status="warnings" if flagged else "projection" if check.get("rejects")==[] else "unverified",
                commission=commission, fees=charges(fees, "fee"),
                buying_power=amount(balance.get("projectedBuyingPower")),
                available=amount(balance.get("projectedAvailableFund")),
                margin=amount(balance.get("projectedMarginRequirement")))


def fetch(client, method, *args, **kwargs):
    from app.data.providers.schwab_auth_state import require_usable_client

    require_usable_client(client)
    response = method(*args, **kwargs)
    if getattr(response, "status_code", None) in (401, 403):
        raise AccountAccessDenied()
    response.raise_for_status()
    return response.json()


def binding(owner, key):
    return hashlib.sha256((owner + ":" + key).encode()).hexdigest()


def mapped_accounts(client, owner):
    accounts = {}
    for row in fetch(client, client.get_account_numbers):
        number, key = row["accountNumber"], row["hashValue"]
        if not re.fullmatch(r"[0-9]{5,24}", number) or not re.fullmatch("[A-Za-z0-9]{8,128}", key):
            raise ValueError()
        handle = hmac.new(_SECRET, (owner+":"+key).encode(), hashlib.sha256).hexdigest()
        accounts[handle] = (number, key)
    return accounts


def read(client, owner, account=None, draft=None):
    """Caller holds the shared OAuth lock. Do not return broker identifiers."""
    accounts = mapped_accounts(client, owner)
    if account is None:
        return {"accounts": [{"id": handle, "suffix": pair[0][-4:],
                             "choice": binding(owner, binding(owner, pair[1]))} for handle, pair in accounts.items()]}
    if account not in accounts:
        raise Expired()
    number, key = accounts[account]
    data = fetch(client, client.get_account, key)["securitiesAccount"]
    if str(data["accountNumber"]) != number:
        raise ValueError()
    balances = data["currentBalances"]
    fields = ("cashBalance", "liquidationValue", "buyingPower", "availableFunds",
              "cashAvailableForTrading", "buyingPowerNonMarginableTrade", "maintenanceRequirement", "initialMarginRequirement",
              "marginBalance", "equity", "optionBuyingPower")
    result = dict(at=datetime.now(timezone.utc).isoformat(),
                  balances={k: amount(balances.get(k)) for k in fields})
    if draft:
        spec = build_preview(owner, draft)
        try:
            raw = fetch(client, client.preview_order, key, spec)
            if str((raw.get("orderStrategy") or {}).get("accountNumber", number)) != number:
                raise ValueError()
            result["preview"] = projection(raw)
        except AccountAccessDenied:
            result["preview"] = {"status": "denied"}
        except Exception:
            result["preview"] = {"status": "unavailable"}
    return result


def observe(owner, account, draft):
    from app.data.providers.schwab_auth import get_schwab_client
    if not authorized(owner):
        raise PermissionError()
    if draft:
        build_preview(owner, draft)
    client = get_schwab_client()
    with schwab_request_lock():
        return read(client, owner, account, draft)
