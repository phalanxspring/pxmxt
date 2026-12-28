"""Display-only index research and futures mids. No tickets or broker writes."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from itertools import permutations
import json
import math
import sqlite3
import time

from app.analytics.session_paper import scenario
from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import exchange_date
from app.services import discovery_chart, index_futures, session_paper
from app.services.exit_study import read

NAMES = {"NDX":"Nasdaq-100 Index", "/NQ":"E-mini Nasdaq-100 Futures",
         "/ES":"E-mini S&P 500 Futures", "QQQ":"Invesco QQQ Trust, Series 1",
         "SPY":"SPDR S&P 500 ETF Trust", "IWM":"iShares Russell 2000 ETF"}


def request(method, symbol, **kwargs):
    from app.data.providers.schwab_auth import get_schwab_client
    from app.data.providers.schwab_concurrency import schwab_request_lock
    from app.services.ticket_broker import fetch
    client = get_schwab_client()
    with schwab_request_lock():
        return fetch(client, getattr(client, method), symbol, **kwargs)


@lru_cache(maxsize=512)
def name(symbol, day):
    if symbol in NAMES:
        return NAMES[symbol]
    item = request("get_quote", symbol)[symbol]
    if item.get("symbol") == symbol:
        value = item.get("reference", {}).get("description")
        if isinstance(value, str):
            return value.strip()[:160]
    return None


def futures(root, now):
    index_futures.request()
    current = index_futures.context(now).get(root)
    rows = []
    try:
        with closing(read(index_futures.ROOT/"index-futures.sqlite")) as db:
            for received, payload in db.execute(
                    "SELECT received,payload FROM samples WHERE received BETWEEN ? AND ? "
                    "ORDER BY received DESC LIMIT 900", (now-5*86400, now)):
                q = json.loads(payload).get(root, {})
                if q.get("status") == "fresh" and 0 <= received-q["at"] <= 15:
                    rows.append(q)
    except (OSError, sqlite3.Error):
        pass
    latest = current or (rows[0] if rows else None)
    if not latest:
        return dict(points=[], status="Waiting for a verified futures quote")
    rows.reverse()
    rows.append(latest)
    points = {int(q["at"]*1000):q["mid"] for q in rows
              if q["contract"] == latest["contract"] and q["at"] <= latest["at"]}
    return dict(points=sorted(points.items()), contract=latest["contract"],
                status="Current midpoint" if current else "Last verified midpoint")


@lru_cache(maxsize=4)
def chain(day, limit, slot):
    return request("get_option_chain", "$NDX", strike_count=32,
                   include_underlying_quote=True, from_date=day, to_date=limit)


def candidates(data, day, limit, now):
    if data.get("symbol") != "$NDX" or data.get("status") != "SUCCESS" or (
            data.get("underlying") or {}).get("symbol") != "$NDX" or data.get("isDelayed") is not False:
        raise ValueError("Unverified chain")
    dates = {datetime.fromisoformat(k.split(":")[0]).date()
             for side in ("call", "put") for k in data[side+"ExpDateMap"]}
    stats = {q["symbol"]:q for side in ("call","put")
             for strikes in data[side+"ExpDateMap"].values()
             for group in strikes.values() for q in group if q.get("symbol")}
    out = []
    for expiry in sorted(dates):
        if not day <= expiry <= limit:
            continue
        session = get_market_session(MarketCalendar.NYSE, expiry)
        if not session or session.market_close.timestamp() <= now:
            continue
        try:
            spot, at, books = session_paper.ndx_books(data, expiry, dte=(expiry-day).days)
        except ValueError:
            continue
        if not 0 < spot < math.inf or not 0 <= now-at <= 15:
            continue
        valid = [q for q in books if q.eligible("NDX", expiry, now)]
        if len(valid)>160 or len({q.name for q in valid}) != len(valid):
            continue
        pairs = [(q, None) for q in valid] + [(None, q) for q in valid]
        pairs.extend((a,b) for a,b in permutations(valid,2) if a.right==b.right and a.strike!=b.strike)
        for buy, sell in pairs:
            prefix = ("bull_" if buy.strike < sell.strike else "bear_") if buy and sell else (
                "long_" if buy else "short_")
            try:
                row = scenario(prefix+(buy or sell).right, buy, sell, spot,
                               session.market_close.timestamp()-now)
            except (ValueError, ArithmeticError):
                continue
            if row:
                legs = [q for q in (buy,sell) if q]
                row.update(volume=min(stats[q.name].get("totalVolume") or 0 for q in legs),
                           interest=min(stats[q.name].get("openInterest") or 0 for q in legs),
                           width=max(200*(q.ask-q.bid)/(q.ask+q.bid) for q in legs))
                out.append(dict(row, expiry=str(expiry), oldest=min(row["oldest"], at)))
    return sorted(out, key=lambda r: -r["ev"]/r["risk"])


def index(dte):
    bars = discovery_chart.recent("NDX")
    result = dict(points=[[b[0], b[4]] for b in bars], rows=[], status="Last completed minute")
    day = exchange_date(datetime.now(timezone.utc))
    limit = day + timedelta(days=dte)
    try:
        data = chain(day, limit, int(time.time()//8))
        now = time.time()
        if data.get("symbol") == "$NDX" and (data.get("underlying") or {}).get("symbol") == "$NDX":
            at = data["underlying"].get("quoteTime")
            spot = data.get("underlyingPrice")
            if at and spot and 0 < spot < math.inf and 0 < at <= now*1000 and (
                    not result["points"] or at > result["points"][-1][0]):
                result["points"].append([at,spot])
                result["status"] = "Last index quote" if data.get("isDelayed") is False else "Delayed or unverified"
        if not session_paper.session_at(now):
            result["notice"] = "Index options closed · historical price only"
        else:
            result["asof"] = now
            result["rows"] = candidates(data, day, limit, now)
            result["notice"] = "NDXP · verified PM contracts only"
    except Exception:
        result["notice"] = "No verified $NDX chain · check Schwab access or try a wider expiration window"
    return result
