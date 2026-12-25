"""Display-only recent completed minute candles. Never an input to order pricing."""
from datetime import datetime, timedelta, timezone
import math
import re
from threading import Lock
import time

_cache = {}
_lock = Lock()
_last = -float("inf")


def normalize(payload,symbol,now):
    if payload.get("symbol")!=symbol or not isinstance(payload.get("candles"),list):
        raise ValueError("Invalid price history")
    bars = {}
    for row in payload["candles"]:
        t = row["datetime"]
        if type(t) is not int or t%60000 or not now-7*86400000<=t<=now-60000:
            continue
        o,h,l,c,v = (row[k] for k in ("open","high","low","close","volume"))
        if (not all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in (o,h,l,c))
                or not l<=min(o,c)<=max(o,c)<=h or type(v) is not int or v<0):
            continue
        if t in bars:
            raise ValueError("Ambiguous bar")
        bars[t] = [t,o,h,l,c,v]
    return [bars[t] for t in sorted(bars)[-1500:]]


def fetch(symbol,now):
    from app.data.providers.schwab import SchwabMarketDataProvider
    from app.data.providers.schwab_auth import get_schwab_client
    from app.data.providers.schwab_auth_state import require_usable_client
    from app.data.providers.schwab_concurrency import schwab_request_lock
    client = get_schwab_client()
    with schwab_request_lock():
        require_usable_client(client)
        response = client.get_price_history_every_minute(symbol,start_datetime=now-timedelta(days=7),
                    end_datetime=now,need_extended_hours_data=True)
    return SchwabMarketDataProvider._json_response(response)


def recent(symbol):
    global _last
    if not re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,14}",symbol):
        return []
    # Only retain verified same-symbol bars inside the original history horizon.
    cached = _cache.get(symbol)
    cutoff = int(time.time()*1000)-7*86400000
    fallback = [row for row in cached[1] if row[0]>=cutoff] if cached else []
    if not _lock.acquire(blocking=False):
        return fallback
    try:
        stamp = time.monotonic()
        cached = _cache.get(symbol)
        if cached and stamp-cached[0]<60:
            return fallback
        if stamp-_last<2:
            return fallback
        _last = stamp
        now = datetime.now(timezone.utc)
        rows = normalize(fetch(symbol,now),symbol,int(now.timestamp()*1000))
        if not rows and fallback:
            return fallback
        if len(_cache)>=16 and symbol not in _cache:
            _cache.pop(next(iter(_cache)))
        _cache[symbol] = (stamp,rows)
        return rows
    except Exception:
        return fallback
    finally:
        _lock.release()
