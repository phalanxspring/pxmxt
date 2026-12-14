"""Fixed public release feeds and regular-session comparison quotes."""
import asyncio
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from math import isfinite
import re
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import httpx
import numpy as np

from app.data.providers.schwab_concurrency import schwab_request_lock
from app.market_calendar import get_market_session, MarketCalendar
from app.market_time import exchange_date
from app.services.position_watch import quote
from app.services.ticket_broker import fetch

SOURCES = {"Fed":"https://www.federalreserve.gov/feeds/press_monetary.xml",
           "BLS":"https://www.bls.gov/feed/bls_latest.rss",
           "Calendar":"https://www.bls.gov/schedule/news_release/bls.ics"}
SYMBOLS = ("SPY","IWM","TLT","SMH")


def parse(name, raw, now):
    text = raw.decode("utf-8-sig")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError("Unsupported XML")
    rows = []
    if name=="Calendar":
        if "BEGIN:VCALENDAR" not in text:
            raise ValueError("Calendar unavailable")
        for event in re.sub(r"\r?\n[ \t]","",text).split("BEGIN:VEVENT")[1:]:
            start = re.search(r"(?m)^DTSTART(?:;TZID=([^:]+))?:(\d{8}T\d{6})(Z?)",event)
            title = re.search(r"(?m)^SUMMARY:(.+)",event)
            if not start or not title:
                continue
            if not start[3] and start[1] not in ("America/New_York","US/Eastern","US-Eastern","Eastern Standard Time"):
                continue
            zone = timezone.utc if start[3] else ZoneInfo("America/New_York")
            at = datetime.strptime(start[2],"%Y%m%dT%H%M%S").replace(tzinfo=zone)
            if at>=now:
                rows.append(dict(at=at.timestamp(),title=title[1].strip()[:180]))
        return sorted(rows,key=lambda x:x["at"])[:12]
    for item in ElementTree.fromstring(text).findall("./channel/item")[:60]:
        try:
            at = parsedate_to_datetime(item.findtext("pubDate",""))
            title = " ".join(item.findtext("title","").split())[:180]
            if title and at.tzinfo and at<=now:
                rows.append(dict(at=at.timestamp(),title=title))
        except (ValueError,TypeError,OverflowError):
            continue
    return sorted(rows,key=lambda x:-x["at"])[:5]


async def releases(name):
    try:
        async with asyncio.timeout(10), httpx.AsyncClient(trust_env=False,timeout=6) as client:
            async with client.stream("GET",SOURCES[name],headers={"User-Agent":"PXM-XT research/1.0"}) as r:
                if r.status_code!=200:
                    return dict(state="HTTP "+str(r.status_code),items=[])
                raw = bytearray()
                async for chunk in r.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw)>1500000:
                        raise ValueError("Feed too large")
        items = parse(name,bytes(raw),datetime.now(timezone.utc))
        return dict(state="available" if items else "no usable entries",items=items)
    except Exception:
        return dict(state="unavailable",items=[])


def market_quotes():
    from app.data.providers.schwab_auth import get_schwab_client
    client = get_schwab_client()
    with schwab_request_lock():
        raw = fetch(client,client.get_quotes,list(SYMBOLS))
    now = datetime.now(timezone.utc)
    session = get_market_session(MarketCalendar.NYSE,exchange_date(now))
    if not session or not session.market_open<=now<session.market_close:
        return {}
    result = {}
    for symbol in SYMBOLS:
        q = quote(raw,symbol,now)
        if (q and q["fresh"] and q["at"]>=session.market_open.timestamp() and
                q["bid"]>0 and isfinite(q["mark"])):
            result[symbol] = [q["mark"],q["at"]]
    return result


def correlations(records):
    """Synchronous adjacent-slot returns only. Never stitch overnight gaps."""
    matched = {s:[] for s in SYMBOLS}
    for (prior,a),(slot,b) in zip(records,records[1:]):
        if slot!=prior+1 or not a or not b:
            continue
        for name in SYMBOLS:
            if not all(key in a and key in b for key in ("QQQ",name)):
                continue
            if any(not 240<=b[k][1]-a[k][1]<=360 for k in ("QQQ",name)):
                continue
            if any(abs(frame["QQQ"][1]-frame[name][1])>45 for frame in (a,b)):
                continue
            matched[name].append((slot,*(b[k][0]/a[k][0]-1 for k in ("QQQ",name))))
    output = []
    for name,values in matched.items():
        correlation = None
        if len(values)>=12:
            _,x,y = np.array(values).T
            if np.std(x)>0 and np.std(y)>0:
                correlation = round(float(np.corrcoef(x,y)[0,1]),4)
        last = values[-1][2] if values and values[-1][0]==records[-1][0] else None
        output.append(dict(symbol=name,pairs=len(values),correlation=correlation,change=last))
    return output
