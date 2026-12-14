"""Bounded public RSS lookup. Only the normalized ticker goes to the feed."""
import asyncio
from datetime import timedelta, timezone
from email.utils import parsedate_to_datetime
import re
from time import monotonic
from xml.etree import ElementTree

import httpx

_cache = {}
URL = "https://feeds.finance.yahoo.com/rss/2.0/headline"


def parse(data, at):
    text = data.decode("utf-8")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        return []
    items = []
    seen = set()
    for item in ElementTree.fromstring(text).findall("./channel/item")[:40]:
        try:
            when = parsedate_to_datetime(item.findtext("pubDate",""))
            if not when.tzinfo or not at-timedelta(days=4) <= when <= at:
                continue
            title = " ".join(item.findtext("title","").split())[:140]
            if title and title.casefold() not in seen:
                seen.add(title.casefold())
                items.append(dict(time=when.astimezone(timezone.utc).isoformat(),title=title))
        except (TypeError, ValueError, OverflowError):
            continue
    return sorted(items, key=lambda x:x["time"], reverse=True)[:3]


async def headlines(symbol, at):
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9._-]{0,31}",symbol):
        return []
    expiry, cached = _cache.get(symbol,(0,[]))
    if expiry>monotonic():
        return [i for i in cached if i["time"] <= at.astimezone(timezone.utc).isoformat()]
    items = []
    try:
        async with asyncio.timeout(1.6), httpx.AsyncClient(trust_env=False, timeout=1.4) as client:
            async with client.stream("GET",URL,params={"s":symbol,"region":"US","lang":"en-US"},
                    headers={"User-Agent":"PXMX-T/1.0","Accept-Encoding":"identity"}) as response:
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_raw():
                    data.extend(chunk)
                    if len(data)>131072:
                        raise ValueError("Feed too large")
                items = parse(data,at)
    except Exception:
        pass
    if len(_cache)>=128:
        _cache.pop(next(iter(_cache)))
    _cache[symbol] = monotonic()+(300 if items else 60),items
    return items
