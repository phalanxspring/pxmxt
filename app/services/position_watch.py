"""Read-only monitoring for one paired owner. Only the binding survives restart."""
import asyncio
from collections import Counter
from threading import BoundedSemaphore
from datetime import datetime, timezone
import json
import logging
import os
import re
from tempfile import NamedTemporaryFile
import time

import httpx

from app.analytics import stability
from app.data.providers.schwab_auth_state import SchwabAuthError
from app.data.option_identity import parse_option_symbol
from app.data.providers.accounts import holding
from app.data.providers.schwab import SchwabMarketDataProvider
from app.data.providers.schwab_concurrency import schwab_request_lock
from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import exchange_date
from app.services import live_analysis, ticket_broker as broker
from app.services.session_preview import session_window

_risk_slot = BoundedSemaphore(1)
MAX_ROWS = 100
POINTS = 240


def persist(owner, selection):
    with NamedTemporaryFile(mode="w", dir=broker.HOME, delete=False) as temp:
        json.dump([owner, selection], temp)
    os.replace(temp.name, broker.HOME / "holding-watch")


def client_for(owner):
    from app.data.providers.schwab_auth import get_schwab_client
    if not broker.authorized(owner):
        raise PermissionError()
    return get_schwab_client()


def bind(owner, handle):
    client = client_for(owner)
    with schwab_request_lock():
        accounts = broker.mapped_accounts(client, owner)
    if handle not in accounts:
        raise broker.Expired()
    number, key = accounts[handle]
    return dict(binding=broker.binding(owner, key), suffix=number[-4:], running=True)


class InventoryError(ValueError):
    """Only fixed local category codes, never response text."""


def failure_code(error, stage):
    if isinstance(error,InventoryError) and error.args and error.args[0] in (
            "account_mismatch","positions_omitted","invalid_inventory","inventory_limit"):
        return error.args[0]
    if isinstance(error,httpx.HTTPStatusError):
        return f"http_{error.response.status_code}"
    if isinstance(error,httpx.TimeoutException):
        return "timeout"
    if isinstance(error,httpx.TransportError):
        return "connection"
    if isinstance(error,SchwabAuthError):
        return "authentication"
    return stage


def collect(owner, selection):
    client = client_for(owner)
    with schwab_request_lock():
        pairs = broker.mapped_accounts(client, owner)
        matched = [(number, key) for number, key in pairs.values() if broker.binding(owner, key) == selection]
        if len(matched) != 1:
            raise broker.Expired()
        number, key = matched[0]
        account = broker.fetch(client, client.get_account, key,
                               fields=[client.Account.Fields.POSITIONS])["securitiesAccount"]
    if str(account["accountNumber"]) != number:
        raise InventoryError("account_mismatch")
    observed = time.time()
    if "positions" not in account:
        raise InventoryError("positions_omitted")
    raw = account["positions"]
    if not isinstance(raw, list):
        raise InventoryError("invalid_inventory")
    if len(raw)>MAX_ROWS:
        raise InventoryError("inventory_limit")
    positions, symbols = [], set()
    for entry in raw:
        try:
            h = holding(entry)
            option = parse_option_symbol(h.symbol) if h.asset == "OPTION" else None
            root = option.root if option else h.symbol
            if option or (h.asset in ("EQUITY", "ETF") and re.fullmatch(r"[A-Z0-9._-]{1,32}", root)):
                symbols.update((h.symbol, root))
            positions.append((h, root, option))
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    quotes = {}
    names = sorted(symbols)
    for i in range(0, len(names), 40):
        try:
            with schwab_request_lock():
                batch = broker.fetch(client, client.get_quotes, names[i:i+40])
            if isinstance(batch, dict):
                quotes.update(batch)
        except Exception:
            # Keep observed positions visible when independent quote coverage fails.
            continue
    return number[-4:], observed, positions, quotes, len(raw)-len(positions)


def quote(data, symbol, now):
    try:
        item = data[symbol]
        if item["symbol"] != symbol:
            return None
        q = item["quote"]
        at = SchwabMarketDataProvider._timestamp(q["quoteTime"])
        bid, ask = broker.amount(q["bidPrice"]), broker.amount(q["askPrice"])
        if bid is None or ask is None or not 0 <= bid <= ask or ask <= 0 or at > now:
            return None
        return dict(mark=(bid+ask)/2, bid=bid, ask=ask, at=at.timestamp(),
                    bid_size=broker.amount(q.get("bidSize")), ask_size=broker.amount(q.get("askSize")),
                    fresh=item.get("realtime") is True and (now-at).total_seconds() <= 30)
    except (KeyError, TypeError, ValueError, ArithmeticError, RuntimeError):
        return None


def point(series, at, value):
    if value is not None and (not series or at > series[-1][0]):
        return (series + [[at, value]])[-POINTS:]
    return series


def evaluate(snapshot, previous, now):
    suffix, observed, positions, quotes, skipped = snapshot
    market = get_market_session(MarketCalendar.NYSE, exchange_date(now))
    active = bool(market and market.market_open <= now < market.market_close)
    prior = {r["symbol"]: r for r in previous}
    counts = Counter(h.symbol for h, _, _ in positions)
    roots = Counter(root for _, root, _ in positions)
    rows = []
    for h, root, option in positions:
        if counts[h.symbol] != 1:
            skipped += 1
            continue
        contract = quote(quotes, h.symbol, now)
        underlying = quote(quotes, root, now)
        avg = float(h.average_price) if h.average_price is not None else None
        size = float(h.quantity)
        pnl = float(h.unrealized_pnl) if h.unrealized_pnl is not None else None
        old = prior.get(h.symbol, {})
        if old.get("quantity") != size or old.get("average") != avg:
            old = {}
        prices = old.get("prices", [])
        if underlying:
            prices = point(prices, underlying["at"], underlying["mark"])
        profits = point(old.get("profits", []), observed, pnl)
        dte = (option.expiration-exchange_date(now)).days if option else None
        strike = float(option.strike) if option else None
        metrics = dict(side="long" if size>0 else "short", kind=option.option_type if option else "equity",
                       dte=dte, move=None, return_pct=None, distance=None, spread=None, itm=None)
        if contract:
            metrics["spread"] = round(100*(contract["ask"]-contract["bid"])/contract["mark"], 2)
            if avg and avg > 0:
                metrics["return_pct"] = round(100*(contract["mark"]/avg-1)*(1 if size>0 else -1), 2)
        if underlying and option:
            metrics["distance"] = round(100*(underlying["mark"]/strike-1), 2) if strike else None
            metrics["itm"] = (underlying["mark"]-strike)*(1 if option.option_type=="call" else -1)>0
        if len(prices)>1 and prices[-1][0]-prices[-2][0] <= 90:
            metrics["move"] = round(100*(prices[-1][1]/prices[-2][1]-1), 3)
        until = min(observed+45, contract["at"]+30, underlying["at"]+30) if contract and underlying else 0
        if active:
            until = min(until, market.market_close.timestamp())
        reason = None
        if not active:
            reason = "Market closed"
        elif not (underlying and contract and underlying["fresh"] and contract["fresh"]) or until<=now.timestamp():
            reason = "Quote missing, delayed or stale"
        elif contract["at"] < market.market_open.timestamp() or underlying["at"] < market.market_open.timestamp():
            reason = "Awaiting regular-session quotes"
        elif not contract["bid"] or metrics["spread"] > 25:
            reason = "Insufficient liquidity or wide spread"
        elif metrics["return_pct"] is None or pnl is None:
            reason = "Incomplete cost or P/L data"
        elif option and not strike:
            reason = "Strike unavailable"
        elif option and dte < 0:
            reason = "Expiration passed. Verify settlement."
        metrics["related"] = roots[root] > 1
        metrics["declining"] = False
        metrics["profit_window"] = False
        if not reason:
            recent = [v for ts, v in profits[-3:] if 0 <= observed-ts <= 75]
            metrics["declining"] = bool(old.get("signal") not in (None, "unavailable") and (
                (len(recent) >= 2 and recent[-2] > 0 >= pnl) or
                (len(recent) == 3 and recent[0] > recent[1] > pnl)))
            streak = old.get("valid_streak",0) if old.get("signal") not in (None,"unavailable") else 0
            if len(recent)==3 and not metrics["related"] and streak>=2:
                # Only share a direction and a bounded fraction, never account amounts.
                metrics["trend"] = "up" if recent[-1]>recent[0] else "down" if recent[-1]<recent[0] else "flat"
                peak = max(recent)
                if peak>0:
                    metrics["giveback_pct"] = round(100*min(1,(peak-pnl)/peak),1)
            if metrics.get("giveback_pct",0)>=50 and metrics.get("trend")=="down":
                metrics["declining"] = True
            exit_side = "bid" if size > 0 else "ask"
            available = contract[exit_side+"_size"] or 0
            favorable = (contract[exit_side]-avg)*size > 0
            metrics["profit_window"] = pnl > 0 and favorable and available >= abs(size)

        window = None
        if not reason and root=="QQQ" and dte==0:
            previous = old.get("exit_window") if old.get("signal")!="unavailable" else None
            stamp = contract["at"]
            if previous and not 0<=stamp-previous["at"]<=45:
                previous = None
            gain = (contract[exit_side]-avg)*size
            metrics["narrowing"] = bool(previous and previous["open"] and stamp>previous["at"]
                and (not metrics["profit_window"] or gain<=previous["gain"]*.75))
            since = previous["since"] if previous and previous["open"] and metrics["profit_window"] else stamp
            window = dict(at=stamp,since=since,gain=gain,open=metrics["profit_window"],
                          seconds=int(stamp-since))
        signal, why = assess(metrics) if not reason else ("unavailable", reason)
        if metrics["related"] and signal != "unavailable":
            why += " Review the whole underlying group before changing any leg."
        raw = quotes.get(h.symbol)
        reference = raw.get("reference") if isinstance(raw,dict) else None
        multiplier = (100 if option and isinstance(reference,dict) and reference.get("multiplier")==100
                      and reference.get("nonStandard") is False else None)
        pop = None
        if not reason and root=="QQQ" and dte==0 and multiplier==100:
            seconds = (market.market_close-now).total_seconds()
            try:
                estimate = stability.holding(option,underlying["mark"],contract["mark"],avg,size,seconds/31536000)
                prior_pop = old.get("leg_pop") if old.get("signal")!="unavailable" else None
                history = prior_pop["points"] if prior_pop else []
                stamp = max(contract["at"],underlying["at"])
                if not history or stamp>history[-1][0]:
                    pop = stability.summarize(history+[[stamp,estimate]],seconds,
                        abs(strike/underlying["mark"]-1))
                elif stamp==history[-1][0]:
                    pop = prior_pop
                if pop:
                    metrics["pop_drop"] = pop["drop"]
            except (ArithmeticError,ValueError,RuntimeError):
                pass
        rows.append(dict(leg_pop=pop,symbol=h.symbol, root=root, asset=h.asset, quantity=size, average=avg,
                         exit_window=window, multiplier=multiplier,
                         value=float(h.market_value) if h.market_value is not None else None, pnl=pnl, strike=strike,
                         expiry=option.expiration.isoformat() if option else None,
                         contract=contract, underlying=underlying, metrics=metrics, until=until,
                         prices=prices, profits=profits, signal=signal, why=why, ai=None,
                         valid_streak=min(3,streak+1) if not reason else 0))
    if skipped:
        for row in rows:
            row.update(signal="unavailable", why="Incomplete inventory. Review missing positions.")
    return dict(state="open" if active else "closed", suffix=suffix, at=observed, skipped=skipped, rows=rows)


def assess(m):
    """Illustrative review thresholds on signed premium changes, never trade instructions."""
    if m.get("giveback_pct",0)>=50 and m.get("trend")=="down":
        return "close", "At least half the recent open profit has eroded across three samples."
    if m["declining"]:
        return "close", "Open P/L fell twice in succession or crossed from profit to zero or loss."
    if m["dte"] == 0:
        return "close", "Expiration is today. Review remaining exposure before the cutoff."
    if not m["related"] and m["return_pct"] <= -25:
        return "close", "Adverse mark movement reached 25% of the average entry price."
    if m["dte"] is not None and m["dte"] <= 7:
        if m["side"] == "short" and (m["itm"] or abs(m["distance"]) <= 2):
            return "roll", "Short option within seven days of expiry and in or near the money. Compare closing with a later expiry."
        if m["side"] == "long" and m["dte"] <= 2:
            return "close", "Long option within two days of expiration. Review remaining time value."
    if not m["related"] and m["return_pct"] >= 50:
        return "close", "Favorable mark movement reached 50% of the average entry price."
    if m["profit_window"] and not m["related"]:
        return "close", "Displayed exit price and size indicate a possible gross profit before costs."
    return "monitor", "No configured expiration or price threshold has fired."


async def review(rows, offset=0):
    """Private fixed-schema review. No identifiers, prices, sizes or account P/L."""
    host = os.getenv("DASHBOARD_QWEN_HOST")
    valid = [r for r in rows if r["signal"] != "unavailable" and r["until"] > time.time()]
    if not host or not valid:
        return
    start = offset % len(valid)
    rotated = valid[start:] + valid[:start]
    group = sorted(rotated, key=lambda r: not r["metrics"]["declining"])[:12] if offset == 0 else rotated[:12]
    if not _risk_slot.acquire(blocking=False):
        return
    try:
        schema = dict(type="object", additionalProperties=False, required=["reviews","reasons"], properties={
            "reasons":dict(type="array",minItems=len(group),maxItems=len(group),
                           items=dict(type="string",enum=["trend","liquidity","expiry","profit","exposure","uncertain"])),
            "reviews":dict(type="array", minItems=len(group), maxItems=len(group),
                           items=dict(type="string", enum=["monitor","close","roll"]))})
        task = dict(model=live_analysis.MODEL, temperature=0, max_tokens=150,
                    response_format=dict(type="json_schema", json_schema=dict(
                        name="position_review", strict=True, schema=schema)), messages=[
                        dict(role="system", content=(
                            "Give one reason tag per row. trend spans three observations. giveback_pct is the "
                            "percentage of the recent positive peak lost, capped at 100. Missing is unknown. "
                            "Review each row in order. Classify as monitor, close review or roll review. "
                            "Return one label per row. No execution. move is percent underlying change, "
                            "distance is percent above strike, return_pct is signed mark change versus "
                            "average price, spread is percent of midpoint. Consider expiry, adverse movement, "
                            "short assignment exposure, liquidity and related legs. A roll review is only "
                            "for an unexpired option with days remaining. No individual exit on a related "
                            "leg based on price alone.")),
                        dict(role="user",content=json.dumps([r["metrics"] for r in group],allow_nan=False))])
        raw = await asyncio.wait_for(live_analysis._completion(f"http://{host}:1234/v1", task), 5)
        reply = json.loads(raw)
        labels = reply["reviews"]
        reasons = reply.get("reasons",[])
        if not isinstance(reasons,list) or len(reasons)!=len(group):
            reasons = [None]*len(group)
        if not isinstance(labels, list) or len(labels) != len(group):
            return
        for row, label, reason in zip(group, labels, reasons):
            m = row["metrics"]
            if label not in ("monitor", "close", "roll") or row["until"] <= time.time():
                continue
            if label == "roll" and not m["dte"]:
                continue
            if m["related"] and label != "monitor" and row["signal"] == "monitor":
                continue
            row["ai"] = label
            if reason in ("trend","liquidity","expiry","profit","exposure","uncertain"):
                if ((reason=="expiry" and m["dte"] is None) or
                        (reason=="trend" and "trend" not in m and not m["declining"])):
                    reason="uncertain"
                row["ai_reason"] = reason
    except Exception:
        pass  # No inferred model opinion on timeout or malformed output.
    finally:
        _risk_slot.release()


class Monitor:
    def __init__(self):
        self.owner = None
        self.selection = None
        self.data = {}
        self.revision = 0
        self.wake = asyncio.Event()
        self.change = asyncio.Lock()
        self.history = []
        self.offset = 0
        self.events = []
        self.active = set()

    def restore(self):
        try:
            path = broker.HOME / "holding-watch"
            owner, selection = json.loads(path.read_text())
            if (broker.authorized(owner) and re.fullmatch("[a-f0-9]{64}", selection["binding"])
                    and re.fullmatch("[0-9]{4}", selection["suffix"])
                    and type(selection["running"]) is bool):
                self.owner, self.selection = owner, selection
        except (OSError, ValueError, KeyError, TypeError):
            return

    def notify(self, report):
        current = set()
        now = time.time()
        for row in report.get("rows", []):
            if row["signal"] == "unavailable" or row["until"] <= now:
                continue
            m = row["metrics"]
            for kind in ("profit_window", "declining", "narrowing", "pop_drop"):
                if not m.get(kind):
                    continue
                identity = (row["symbol"], row["quantity"], row["average"], kind)
                current.add(identity)
                if identity in self.active:
                    continue
                side = "bid" if row["quantity"] > 0 else "ask"
                self.events.insert(0, dict(kind=kind, symbol=row["symbol"], at=report["at"],
                    leg_pop=row.get("leg_pop",{}).get("live") if kind=="pop_drop" else None,
                    pnl=row["pnl"], previous=row["profits"][-2][1] if len(row["profits"])>1 else None,
                    side=side, price=row["contract"][side], related=m["related"],
                    signal=row["signal"], ai=row["ai"], why=row["why"],
                    ai_reason=row.get("ai_reason"),giveback=m.get("giveback_pct")))
        self.events = self.events[:100]
        self.active = current

    def status(self, owner, full=False):
        if owner != self.owner or not self.selection:
            return dict(state="unselected", running=False)
        sel = self.selection
        public_id = broker.binding(owner, sel["binding"])
        state = "starting" if sel["running"] else "paused"
        result = dict(state=state, running=sel["running"], selected=public_id, suffix=sel["suffix"])
        result["events"] = self.events if full else []
        result["count"] = sum(int(r["metrics"].get(kind,False)) for r in self.data.get("rows", [])
                              if r["signal"] != "unavailable" and r["until"] > time.time()
                              for kind in ("profit_window","declining","narrowing","pop_drop"))
        if full and self.data:
            result.update(self.data)
            result["server_time"] = time.time()
            if result.get("rows"):
                result["rows"] = [
                    r if r["until"] > result["server_time"] or r["signal"] == "unavailable"
                    else dict(r, signal="unavailable", why="Quote expired", ai=None)
                    for r in result["rows"]]
        return result

    async def configure(self, owner, handle=None, running=None):
        async with self.change:
            if handle:
                selection = await asyncio.to_thread(bind, owner, handle)
            elif self.owner == owner and self.selection and type(running) is bool:
                selection = dict(self.selection, running=running)
            else:
                raise broker.Expired()
            persist(owner, selection)
            if not self.selection or self.selection["binding"] != selection["binding"] or self.owner != owner:
                self.events = []
            self.active = set()
            self.owner, self.selection = owner, selection
            self.revision += 1
            self.data, self.history, self.offset = {}, [], 0
            self.wake.set()
            return self.status(owner)

    async def cycle(self):
        revision = self.revision
        stage = "inventory"
        try:
            snapshot = await asyncio.to_thread(collect, self.owner, self.selection["binding"])
            if revision != self.revision:
                return 0
            stage = "analysis"
            report = evaluate(snapshot, self.history, datetime.now(timezone.utc))
            if report["state"] == "open":
                await review(report["rows"], self.offset)
            delay = 15 if report["state"] == "open" else 120
            if report["state"] == "closed":
                _, opening = session_window(datetime.now(timezone.utc))
                if opening:
                    delay = max(1, min(delay, opening.timestamp()-time.time()))
        except (broker.AccountAccessDenied, broker.Expired, PermissionError):
            report, delay = dict(state="denied"), 120
        except Exception as error:
            report, delay = dict(state="unavailable",failure=failure_code(error,stage)), 60
        if revision == self.revision:
            status = report.get("failure",report["state"])
            if status != self.data.get("failure",self.data.get("state")):
                logging.getLogger(__name__).warning("Holdings monitor status %s",status)
            if "rows" in report:
                try:
                    from app.services.reported_outcomes import observe
                    observe(self.owner, self.selection["binding"], report)
                except (OSError, ValueError, TypeError, KeyError):
                    report["history_unavailable"] = True
            self.notify(report)
            self.data = report
            if "rows" in report:
                self.history = report["rows"]
            else:
                self.history = [dict(r, signal="unavailable") for r in self.history]
            self.offset += 12
        return delay

    async def run(self):
        self.wake = asyncio.Event()
        self.restore()
        while True:
            self.wake.clear()
            if self.selection and self.selection["running"] and broker.authorized(self.owner):
                delay = await self.cycle()
                try:
                    await asyncio.wait_for(self.wake.wait(), delay)
                except asyncio.TimeoutError:
                    pass
            else:
                await self.wake.wait()


monitor = Monitor()
