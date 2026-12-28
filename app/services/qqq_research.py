"""Opt-in single-worker QQQ research. No accounts, previews or order credentials."""
import asyncio
import gzip
import json
import os
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import shutil
import sqlite3
import time

from app.services import market_http_errors as market_http

from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import exchange_date
from app.services.session_preview import session_window
from app.services.opportunity_discovery import OpportunityDiscoveryService
from app.schemas.opportunity_requests import AllDiscoveryRequest

ROOT = Path.home()/".local/share/pxmxt-paper/qqq-research"
PERIOD = 300
RESERVE = 5 * 1024**3
POLICY = AllDiscoveryRequest(min_dte=0, max_dte=60, strike_count=16, limit=25,
    minimum_probability_of_profit=.4, maximum_loss=5000, minimum_volume=0,
    minimum_open_interest=0, research_mode=True)


class Capture(OpportunityDiscoveryService):
    """Retain the quality-filtered chain used in exactly one discovery pass."""

    def _prepare_snapshot(self, chain, evaluated_at, config, quality_config):
        snapshot = super()._prepare_snapshot(chain, evaluated_at, config, quality_config)
        self.prepared = snapshot[0]
        return snapshot


def collect():
    from app.api.dependencies import create_opportunity_discovery_service
    from app.api.routes.opportunities import discover_all

    def factory():
        nonlocal scan
        service = create_opportunity_discovery_service()
        scan = Capture(service._market_data, limits=service._limits)
        return scan

    scan = None
    result = discover_all("QQQ", POLICY, factory)
    return scan.prepared, result


def followup(prior, chain, at):
    """Mark original contracts even if they dropped out of the rankings."""
    elapsed = (at-datetime.fromisoformat(prior["at"])).total_seconds()
    if not 270 <= elapsed <= 330:
        return []
    quotes = {q.contract.contract_symbol:q for q in chain.contracts}
    outcomes = []
    for row in prior["forecasts"]:
        change = 0
        for leg in row["legs"]:
            q = quotes.get(leg["id"])
            if (not q or q.contract.expiration.isoformat()!=leg["expiry"]
                    or q.contract.multiplier!=leg["multiplier"] or q.bid<=0
                    or q.quote_timestamp<=datetime.fromisoformat(leg["time"])):
                change = None
                break
            change += leg["side"]*((q.bid+q.ask)/2-leg["entry"])*leg["multiplier"]
        outcomes.append(dict(rank=row["rank"], midpoint_pnl=None if change is None
                             else round(change-row["commission"], 4)))
    return outcomes


def benchmark(q, spot, at):
    from app.analytics.american import american_price
    from app.analytics.pricing import black_scholes
    from app.expiration_time import resolve_expiration_timing
    c = q.contract
    if not q.implied_volatility or c.metadata.exercise_style != "american":
        return None
    try:
        years = resolve_expiration_timing(c,evaluated_at=at).time_to_expiry
        args = (c.option_type,spot,c.strike,years,q.implied_volatility,
                POLICY.risk_free_rate,POLICY.dividend_yield)
        return dict(crr=american_price(*args), bs=black_scholes(*args).price,
                    midpoint=(q.bid+q.ask)/2)
    except (ArithmeticError, ValueError):
        return None


def errors(prior,chain,at):
    """Compare both frozen marks against identical subsequent mids, including a carry-forward baseline."""
    if not 270 <= (at-datetime.fromisoformat(prior["at"])).total_seconds() <= 330:
        return []
    previous = {leg["id"]:leg for row in prior["forecasts"] for leg in row["legs"]}
    rows = []
    for q in chain.contracts:
        name = q.contract.contract_symbol
        values = prior["checks"].get(name)
        if not values or q.bid<=0:
            continue
        leg = previous[name]
        if (q.contract.expiration.isoformat()!=leg["expiry"] or q.contract.multiplier!=leg["multiplier"]
                or q.quote_timestamp<=datetime.fromisoformat(leg["time"])):
            continue
        errors = {k:abs(v-(q.bid+q.ask)/2) for k,v in values.items()}
        mix = prior.get("today",{}).get("weights")
        if mix is not None:
            from app.services.model_lab import KEYS
            mark = sum(w*values[key] for w,key in zip(mix,KEYS,strict=True))
            errors["blend"] = abs(mark-(q.bid+q.ask)/2)
        rows.append(errors)
    return rows


def snapshot(prepared, result, market):
    from app.services.live_analysis import evidence
    chain = prepared.chain
    at = result.evaluated_at
    if (chain.underlying_symbol!="QQQ" or result.symbol!="QQQ"
            or not market.market_open <= chain.as_of <= at < market.market_close
            or result.quality.underlying_observation.observed_at < market.market_open):
        raise ValueError("Wrong session")
    quotes = {q.contract.contract_symbol:q for q in chain.contracts
              if q.quote_timestamp>=market.market_open and
              0 <= (q.contract.expiration-market.session_date).days <= 60}
    if not quotes:
        raise ValueError("No eligible quotes")
    chain = chain.model_copy(update={"contracts":list(quotes.values()), "ingestion_report":None})
    rows = []
    for ev,item in zip(evidence(result),result.opportunities,strict=True):
        if not all(name in quotes for name in ev.contracts):
            continue
        legs = []
        for i,name in enumerate(ev.contracts):
            q = quotes[name]
            side = -1 if i or ev.strategy.startswith("short_") else 1
            legs.append(dict(id=name, side=side, time=q.quote_timestamp.isoformat(),
                             expiry=q.contract.expiration.isoformat(), multiplier=q.contract.multiplier,
                             entry=q.ask if side==1 else q.bid))
        rows.append(dict(**ev.model_dump(mode="json"), legs=legs,
                         commission=getattr(item,"opportunity",item).commission_cost))
    names = sorted({leg["id"] for row in rows for leg in row["legs"]})
    checks = {name:benchmark(quotes[name],chain.underlying_price,at) for name in names}
    return chain, dict(spot_time=result.quality.underlying_observation.observed_at.isoformat(), checks=checks, at=at.isoformat(), model="BS-v1", policy=POLICY.model_dump(mode="json"),
                       original=prepared.original_contract_count, forecasts=rows)


def encode(data):
    return gzip.compress(json.dumps(data,allow_nan=False,separators=(",",":")).encode(), compresslevel=3)


def upstream(error):
    """Only inspect the explicit exception chain. Never store request details."""
    from fastapi import HTTPException
    if not isinstance(error, HTTPException) or error.status_code != 502:
        return None, None
    from app.data.providers.schwab import SchwabDataError
    cause = error.__cause__
    category = "unclassified market data failure"
    for _ in range(5):
        if isinstance(cause, market_http.STATUS):
            status = cause.response.status_code
            label = f"upstream HTTP {status}"
            delay = cause.response.headers.get("retry-after", "2").strip()
            if (status in (408,500,502,503,504) and delay.isascii()
                    and delay.isdecimal() and len(delay)<=2 and int(delay)<=8):
                return label, max(2,int(delay))
            return label, None
        if isinstance(cause, market_http.TIMEOUT):
            return "upstream timeout", 2
        # Only fixed labels. No request details or exception text, no extra retries.
        if isinstance(cause, market_http.TRANSPORT):
            category = "upstream transport error"
        elif isinstance(cause, json.JSONDecodeError):
            category = "invalid market data JSON"
        elif isinstance(cause, SchwabDataError):
            category = "Schwab provider error"
        elif isinstance(cause, (ValueError, TypeError, KeyError, ArithmeticError)):
            category = "market data validation error"
        if cause is None:
            break
        cause = cause.__cause__
    return category, None


def read_slot(root, slot, market, read, extra):
    try:
        return read(), None
    except Exception as exc:
        reason, delay = upstream(exc)
        deadline = min(slot*PERIOD+75, market.market_close.timestamp())
        if delay is None or time.time()+delay>=deadline:
            raise
        time.sleep(delay)
        now=time.time()
        if (int(now)//PERIOD!=slot or now>=deadline or not (root/"enabled").is_file()
                or shutil.disk_usage(root).free < RESERVE):
            raise
    extra.clear()
    return read(), reason


class Collector:
    def __init__(self, root=ROOT):
        self.root = root
        self.report = dict(state="disabled")

    def tick(self, now, read=collect):
        if not (self.root/"enabled").is_file():
            self.report = dict(state="disabled")
            return 30
        if shutil.disk_usage(self.root).free < RESERVE:
            self.report = dict(state="storage paused")
            return 300
        market = get_market_session(MarketCalendar.NYSE, exchange_date(now))
        upcoming = session_window(now)[1]
        path = self.root/"samples.sqlite"
        os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
        with closing(sqlite3.connect(path,timeout=2)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS samples(
                slot INTEGER PRIMARY KEY, attempted TEXT NOT NULL, state TEXT NOT NULL,
                contracts INTEGER, forecasts INTEGER, matched INTEGER, pairs INTEGER, bs REAL, crr REAL, midpoint REAL, payload BLOB)""")
            if upcoming:
                delay = (upcoming-now).total_seconds()+15
                state = "waiting for open"
            else:
                elapsed = (now-market.market_open).total_seconds()
                slot = int(now.timestamp())//PERIOD
                delay = PERIOD-elapsed%PERIOD+15
                if elapsed%PERIOD < 15:
                    delay -= PERIOD
                elif elapsed%PERIOD < 75:
                    with db:
                        claimed = db.execute("INSERT OR IGNORE INTO samples(slot,attempted,state) VALUES(?,?,'interrupted')",
                                             (slot, now.isoformat())).rowcount
                    if claimed:
                        self.record(db,slot,market,read)
                state = "scheduled"
            total,ok,matched = db.execute("SELECT count(*),count(payload),coalesce(sum(matched),0) FROM samples").fetchone()
            last = db.execute("SELECT attempted,state,contracts,forecasts,matched FROM samples ORDER BY slot DESC LIMIT 1").fetchone()
            scores = db.execute("SELECT sum(pairs),sum(bs),sum(crr),sum(midpoint) FROM samples").fetchone()
            self.report = dict(state=state, scores=scores, next=now.timestamp()+delay, attempts=total,
                               saved=ok, matched=matched, last=last)
            return max(1,min(delay,60))

    def record(self,db,slot,market,read):
        from fastapi import HTTPException
        try:
            from app.data.providers.schwab import research_volume
            extra = {}
            token = research_volume.set(extra)
            try:
                captured, retry_reason = read_slot(self.root,slot,market,read,extra)
                chain, data = snapshot(*captured,market)
                if retry_reason:
                    data["recovered_from"] = retry_reason
            finally:
                research_volume.reset(token)
            data.update(extra)
            if self.root == ROOT:
                from app.services import index_futures, session_risk
                at = datetime.fromisoformat(data["at"])
                try:
                    futures = index_futures.context(at.timestamp())
                    risk = session_risk.describe(at,chain.underlying_price)
                except Exception:
                    # Optional context must never drop an otherwise valid chain.
                    futures, risk = {}, None
                from app.services import flow_stream
                try:
                    flow_stream.select(data)
                    flow = flow_stream.context(at.timestamp())
                    if flow:
                        data["order_flow"] = flow
                except (KeyError,ValueError,TypeError):
                    pass
                if futures:
                    data["index_futures"] = futures
                if risk:
                    data["session_risk"] = risk
            if int(datetime.fromisoformat(data["at"]).timestamp())//PERIOD != slot:
                raise ValueError("Observation outside sampling slot")
            previous = db.execute("SELECT payload,slot FROM samples WHERE slot<? AND payload IS NOT NULL ORDER BY slot DESC LIMIT 1",(slot,)).fetchone()
            marks = []
            checks = []
            try:
                prior = json.loads(gzip.decompress(previous[0])) if previous else {}
            except (OSError,EOFError,ValueError):
                prior = {}
                previous = None
            if previous and previous[1]==slot-1:
                checks = errors(prior,chain,datetime.fromisoformat(data["at"]))
                marks = followup(prior,chain,datetime.fromisoformat(data["at"]))
            if marks and prior.get("index_futures"):
                from app.services.index_futures import audit
                try:
                    data["futures_followup"] = audit(prior,marks)
                except (ValueError, KeyError, TypeError, AttributeError):
                    pass
            from app.services.model_lab import accumulate
            data.update(accumulate(prior,datetime.fromisoformat(data["at"]),market,chain.underlying_price,checks))
            data.update(chain=chain.model_dump(mode="json"), prior_slot=slot-1, marks=marks)
            payload = encode(data)
        except Exception as error:
            state = "unavailable"
            if isinstance(error,HTTPException):
                state = "scan rejected "+str(error.status_code)
                category, _ = upstream(error)
                if category:
                    state += " · "+category
            with db:
                db.execute("UPDATE samples SET state=? WHERE slot=?",(state,slot))
            return
        with db:
            db.execute("""UPDATE samples SET state='saved',contracts=?,forecasts=?,matched=?,pairs=?,bs=?,crr=?,midpoint=?,payload=?
                          WHERE slot=?""",(len(chain.contracts),len(data["forecasts"]),
                          sum(r["midpoint_pnl"] is not None for r in marks),len(checks),
                          *(sum(row[key] for row in checks) for key in ("bs","crr","midpoint")),payload,slot))

    async def run(self):
        while True:
            try:
                delay = await asyncio.to_thread(self.tick, datetime.now(timezone.utc))
            except Exception:
                self.report = dict(state="collector unavailable")
                delay = 60
            await asyncio.sleep(delay)


collector = Collector()
