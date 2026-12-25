"""Read-only /NQ and /ES snapshots. No direction inferred from unsigned volume."""
import asyncio
from collections import deque
from contextlib import closing
import json
import math
import os
import re
import sqlite3
import time

from app.services.qqq_research import ROOT

ROOTS = ("/NQ", "/ES")
_history = deque(maxlen=256)
_requested = False


def request():
    global _requested
    _requested = True


def fetch():
    from app.data.providers.schwab import SchwabMarketDataProvider
    from app.data.providers.schwab_auth import get_schwab_client
    from app.data.providers.schwab_auth_state import require_usable_client
    from app.data.providers.schwab_concurrency import schwab_request_lock
    client = get_schwab_client()
    with schwab_request_lock():
        require_usable_client(client)
        return SchwabMarketDataProvider._json_response(client.get_quotes(list(ROOTS)))


def number(x):
    return type(x) in (int, float) and 0 <= x < 1e14 and math.isfinite(x)


def parse(raw, root, now):
    item = raw.get(root, {})
    ref, q = item.get("reference") or {}, item.get("quote") or {}
    name = ref.get("futureActiveSymbol")
    if not item:
        return {"status":"missing root"}
    if (item.get("assetMainType") != "FUTURE" or not isinstance(name,str)
            or not re.fullmatch(root+r"[HMUZ]\d{2}", name)
            or item.get("symbol") not in (root, name)
            or ref.get("futureIsActive") is not True):
        return {"status":"unverified contract"}
    if item.get("realtime") is not True:
        return {"status":"delayed or unverified"}
    ts = q.get("quoteTime")
    if not number(ts) or not 0 <= now-ts/1000 <= 15:
        return {"status":"stale or missing"}
    bid, ask = q.get("bidPrice"), q.get("askPrice")
    if (not number(bid) or not number(ask) or not 0 < bid <= ask
            or str(q.get("securityStatus","Normal")).lower() != "normal"):
        return {"status":"invalid market"}
    out = dict(status="fresh", contract=name, at=ts/1000, mid=(bid+ask)/2,
               spread=round(ask-bid,4))
    b,a = q.get("bidSize"),q.get("askSize")
    if number(b) and number(a) and a+b:
        out["book_imbalance"] = round((b-a)/(b+a),3)
    if number(q.get("totalVolume")):
        out["volume"] = q["totalVolume"]
    trade = q.get("tradeTime")
    if number(trade) and 0 <= now-trade/1000 <= 15 and number(q.get("lastSize")):
        out["last_size"] = q["lastSize"]
        out["trade_at"] = trade/1000
    return out


def metrics(row, prior):
    out = row.copy()
    points = [x for x in prior if x.get("contract")==row["contract"] and x["at"]<row["at"]]
    for minutes in (1,5,15):
        def anchor(n):
            target = row["at"]-60*minutes*n
            return min((x for x in points if abs(x["at"]-target)<=12),
                       key=lambda x:abs(x["at"]-target),default=None)
        prev = anchor(1)
        if not prev:
            continue
        change = round(100*(row["mid"]/prev["mid"]-1),4)
        label = str(minutes)+"m"
        out["pct_"+label] = change
        def rate(x,y):
            window = [x]+[p for p in points if x["at"]<p["at"]<y["at"]]+[y]
            if any("volume" not in p for p in window) or any(
                    a["volume"]>b["volume"] for a,b in zip(window,window[1:])):
                return None
            return (y["volume"]-x["volume"])*60/(y["at"]-x["at"])
        pace = rate(prev,row)
        if pace is not None:
            out["contracts_per_min_"+label] = round(pace,2)
            earlier = anchor(2)
            base = earlier and rate(earlier,prev)
            if base:
                out["pace_ratio_"+label] = round(pace/base,3)
    return out


def context(now):
    history = [(t,p) for t,p in list(_history) if t<=now]
    if not history or now-history[-1][0]>15:
        return {}
    result = {}
    for root in ROOTS:
        x = history[-1][1][root]
        if x.get("status")!="fresh" or not 0<=now-x["at"]<=15:
            continue
        data = metrics(x,[p[root] for _,p in history[:-1]])
        if now-data.get("trade_at",now)>15:
            data.pop("last_size",None)
        result[root] = data
    if len(result)==2:
        nq,es = (result[r] for r in ROOTS)
        if abs(nq["at"]-es["at"])<=3 and all("pct_5m" in p for p in (nq,es)):
            result["relative_5m_pp"] = round(nq["pct_5m"]-es["pct_5m"],4)
    return result


def sample():
    try:
        raw = fetch()
        now = time.time()
        payload = {}
        for r in ROOTS:
            try:
                payload[r] = parse(raw,r,now)
            except (TypeError, ValueError, AttributeError, ArithmeticError):
                payload[r] = {"status":"malformed quote"}
    except Exception:
        now = time.time()
        payload = {r:{"status":"request unavailable"} for r in ROOTS}
    _history.append((now,payload))
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = ROOT/"index-futures.sqlite"
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    with closing(sqlite3.connect(path,timeout=2)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS samples(received REAL PRIMARY KEY, payload TEXT)")
        db.execute("INSERT INTO samples VALUES(?,?)",(now,json.dumps(payload,allow_nan=False)))
        db.execute("DELETE FROM samples WHERE received<?",(now-365*86400,))


async def run():
    global _requested
    probe = ROOT/"futures-probe-request"
    from datetime import datetime, timezone
    from app.market_calendar import MarketCalendar, is_market_open
    scheduled = None
    while True:
        try:
            now = time.time()
            slot = int(now)//300
            if (scheduled != slot and 9<=now%300<15 and (ROOT/"enabled").is_file()
                    and is_market_open(MarketCalendar.NYSE,datetime.fromtimestamp(now,timezone.utc))):
                scheduled = slot
                request()
            if probe.is_file():
                probe.unlink()
                request()
            if _requested:
                _requested = False
                try:
                    await asyncio.to_thread(sample)
                finally:
                    await asyncio.sleep(7)
        except Exception:
            import logging
            logging.getLogger(__name__).warning("Futures archive unavailable")
        await asyncio.sleep(1)


GUIDE = ("Advisory only. Compare NQ vs ES percent momentum and contracts/min pace ratios "
         "vs preceding windows. Volume and last size are unsigned, book imbalance is displayed "
         "liquidity only. Flag conflicting signals. Session risk counts same time and day-move "
         "bucket peers touching vs closing 0.5% above/below current price, flip across prior close. "
         "Consider recent reversal. Sparse or missing evidence cannot support confidence. "
         "Do not change probabilities. ")


def audit(prior, marks):
    """Join frozen signals to subsequent midpoint marks, never current forecasts."""
    pair = prior.get("index_futures",{})
    nq,es = (pair.get(r,{}) for r in ROOTS)
    if "relative_5m_pp" not in pair or "pace_ratio_5m" not in nq:
        return []
    directions = {"bull_call":1,"bull_put":1,"bear_call":-1,"bear_put":-1,
                  "long_call":1,"long_put":-1,"short_call":-1,"short_put":1}
    strategies = {r["rank"]:r["strategy"] for r in prior["forecasts"]}
    result = []
    for mark in marks:
        strategy = strategies.get(mark["rank"])
        if strategy not in directions:
            continue
        a,b = (directions[strategy]*x["pct_5m"] for x in (nq,es))
        group = "aligned" if min(a,b)>0 else "opposed" if max(a,b)<0 else "mixed"
        result.append(dict(rank=mark["rank"],strategy=strategy,group=group,
                           nq_accelerating=nq["pace_ratio_5m"]>1,
                           midpoint_pnl=mark["midpoint_pnl"]))
    return result
