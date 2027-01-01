"""Display-only recent completed minute candles. Never an input to order pricing."""
from datetime import datetime, timedelta, timezone
import math
import re
from threading import Lock
import time

_cache = {}
_lock = Lock()
_last = -float("inf")


def normalize(payload,symbol,now,*,full=False):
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
    keys=sorted(bars)
    return [bars[t] for t in (keys if full else keys[-1500:])]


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


def recent(symbol,*,full=False):
    global _last
    if not re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,14}",symbol):
        return []
    # Only retain verified same-symbol bars inside the original history horizon.
    cached = _cache.get(symbol)
    cutoff = int(time.time()*1000)-7*86400000
    fallback = [row for row in cached[1] if row[0]>=cutoff] if cached else []
    if not full:
        fallback=fallback[-1500:]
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
        wire = "$NDX" if symbol=="NDX" else symbol
        rows = normalize(fetch(wire,now),wire,int(now.timestamp()*1000),full=True)
        if not rows and fallback:
            return fallback
        if len(_cache)>=16 and symbol not in _cache:
            _cache.pop(next(iter(_cache)))
        _cache[symbol] = (stamp,rows)
        return rows if full else rows[-1500:]
    except Exception:
        return fallback
    finally:
        _lock.release()


def sessions(rows,now):
    """Latest completed traded minutes, with exchange-calendar boundaries."""
    from app.market_calendar import get_market_session, MarketCalendar
    from app.market_time import EXCHANGE_TIMEZONE as eastern
    today=now.astimezone(eastern).date()
    prices=dict(close=None,premarket=None,after=None)
    windows=[]
    ms=lambda dt:int(dt.timestamp()*1000)
    indexed={r[0]:r for r in rows if r[5]>0 and r[0]+60000<=ms(now)}
    for offset in range(-7,9):
        day=today+timedelta(days=offset)
        session=get_market_session(MarketCalendar.NYSE,day)
        if not session:
            continue
        start,end=ms(session.market_open),ms(session.market_close)
        early=ms(datetime.combine(day,datetime.min.time(),eastern)+timedelta(hours=4))
        late=early+16*3600000
        for a,b in ((early,start),(end,late)):
            if b>=ms(now):
                windows.append([a,b])
        if early>ms(now):
            continue
        for name,a,b in (("premarket",early,start),("close",end-60000,end),("after",end,late)):
            if (b if name=="close" else a)>ms(now):
                continue
            # Avoid silently substituting an older day if this session has no bars.
            prices[name]=None
            for t in range(b-60000,a-1,-60000):
                if t in indexed:
                    prices[name]=dict(price=indexed[t][4],at=t+60000)
                    break
    return dict(prices=prices,windows=windows)


def archived(root, symbol, now):
    """Display-only last trades, keyed by actual trade time, never synthetic OHLC."""
    import json
    import sqlite3
    from contextlib import closing
    from app.market_calendar import get_market_session, MarketCalendar
    from app.market_time import EXCHANGE_TIMEZONE
    from app.services import market_snapshots as snapshots, strike_desk
    from app.services.exit_study import read

    result = dict(samples=[], prices=dict(close=None, premarket=None, after=None))
    if symbol not in snapshots.BASKET:
        return result
    end = now.timestamp()
    start = end-7*86400
    points = {}
    batch = snapshots.BASKET.index(symbol)//80
    try:
        with snapshots.read(root) as db:
            for raw, received in db.execute(
                """SELECT body,received FROM quotes WHERE slot BETWEEN ? AND ?
                   AND batch=? AND state='received' ORDER BY slot DESC LIMIT 2016""",
                (start,end,batch)):
                try:
                    row = json.loads(raw)[symbol]
                    price = snapshots.number(row["last"])
                    at = snapshots.number(row["trade_at"])
                    if row["realtime"] is True and price and at and start<=at<=received<=end:
                        points.setdefault(int(at*1000),price)
                except (ValueError,KeyError,TypeError):
                    continue
    except sqlite3.Error:
        pass
    days = {}
    for i in range(8):
        day = now.astimezone(EXCHANGE_TIMEZONE).date()-timedelta(days=i)
        session = get_market_session(MarketCalendar.NYSE,day)
        if session:
            days[day]=session
    if symbol=="QQQ":
        recent = next((s for s in days.values() if s.market_close<=now),None)
        if recent and recent.market_close.timestamp()>=start:
            try:
                with closing(read(root/strike_desk.FILE)) as db:
                    row = db.execute("SELECT price FROM closes WHERE day=? AND received<=?",
                                     (str(recent.session_date),end)).fetchone()
                if row and snapshots.number(row[0]):
                    at = int(recent.market_close.timestamp()*1000)
                    result["prices"]["close"]=dict(at=at,price=row[0])
                    points[at]=row[0]
            except sqlite3.Error:
                pass
    for at,price in sorted(points.items()):
        local = datetime.fromtimestamp(at/1000,EXCHANGE_TIMEZONE)
        session = days.get(local.date())
        if not session or not 4<=local.hour<20:
            continue
        result["samples"].append([at,price])
        if local<session.market_open:
            result["prices"]["premarket"]=dict(at=at,price=price)
        elif local>session.market_close:
            result["prices"]["after"]=dict(at=at,price=price)
    return result
