"""Fixed public sources. Never send account, order or position data."""
import asyncio
from datetime import date, datetime, timezone, timedelta
import json
import os
import re

import httpx

from app.services import discovery_news, market_context

ISSUERS = {
    "NVDA": (1045810,"Nvidia"), "MSFT": (789019,"Microsoft"),
    "AAPL": (320193,"Apple"), "AMZN": (1018724,"Amazon"),
    "GOOGL": (1652044,"Alphabet"), "META": (1326801,"Meta Platforms"),
    "AVGO": (1730168,"Broadcom"), "TSLA": (1318605,"Tesla"), "AMD": (2488,"AMD"),
}
URLS = {**market_context.SOURCES,
    "Fed speeches":"https://www.federalreserve.gov/feeds/speeches.xml",
    "BEA":"https://apps.bea.gov/rss/rss.xml",
    "BEA calendar":"https://www.bea.gov/news/schedule/ics/online-calendar-subscription.ics",
    "Invesco":"https://dng-api.invesco.com/cache/v1/accounts/en_US/shareclasses/QQQ/holdings/fund?idType=ticker&interval=monthly&productType=ETF",
    "GDELT":"https://api.gdeltproject.org/api/v2/doc/doc",
}
CALENDARS = {"Calendar","BEA calendar"}


def weights(raw, now):
    data = json.loads(raw)
    day = date.fromisoformat(data["effectiveDate"])
    if data["cusip"]!="QQQ" or not 0 <= (now.date()-day).days <= 45:
        raise ValueError("Unsupported weights")
    result = {}
    for row in data["holdings"]:
        ticker = row.get("ticker")
        if ticker=="GOOG":
            ticker = "GOOGL"
        if ticker in ISSUERS:
            value = float(row["percentageOfTotalNetAssets"])
            if not 0<value<25:
                raise ValueError("Invalid weight")
            result[ticker] = result.get(ticker,0)+value
    if len(result)<5 or sum(result.values())>100:
        raise ValueError("Incomplete weights")
    return dict(day=str(day),values=result)


def parse(name, raw, now):
    if name=="Invesco":
        return weights(raw,now)
    if name in CALENDARS:
        return market_context.parse("Calendar",raw.replace(b"DTSTART;VALUE=DATE-TIME:",b"DTSTART:"),now-timedelta(minutes=10))
    if name=="GDELT":
        # GDELT supplies first detection time rather than verified publication.
        rows = []
        for a in json.loads(raw)["articles"][:20]:
            try:
                stamp = datetime.strptime(a["seendate"],"%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
                title = " ".join(a["title"].split())[:180]
                if title and 0<=(now-stamp).total_seconds()<=7200:
                    rows.append(dict(at=stamp.timestamp(),title=title,domain=str(a.get("domain",""))[:80]))
            except (ValueError,KeyError,TypeError):
                continue
        return rows
    if name.startswith("SEC "):
        ticker = name.split()[1]
        data = json.loads(raw)
        if int(data["cik"])!=ISSUERS[ticker][0]:
            raise ValueError("Wrong issuer")
        f = data["filings"]["recent"]
        rows = []
        for form,stamp,items,number in zip(f["form"],f["acceptanceDateTime"],f["items"],f["accessionNumber"]):
            if form not in ("8-K","10-Q","10-K","8-K/A"):
                continue
            at = datetime.fromisoformat(stamp)
            if at.tzinfo and 0<=(now-at).total_seconds()<=86400:
                rows.append(dict(at=at.timestamp(),title=f"{ticker} {form} items {items} filing {number}"))
        return rows[:5]
    if name.startswith("Yahoo "):
        return [dict(at=datetime.fromisoformat(x["time"]).timestamp(),title=x["title"])
                for x in discovery_news.parse(raw,now)]
    return market_context.parse(name,raw,now)


async def fetch(name):
    params = {}
    agent = "PXMX-T research/1.0"
    if name.startswith("Yahoo "):
        ticker = name.split()[1]
        if ticker not in (*ISSUERS,"QQQ"):
            raise ValueError("Ticker out of scope")
        url = discovery_news.URL
        params = dict(s=ticker,region="US",lang="en-US")
    elif name.startswith("SEC "):
        contact = os.getenv("DASHBOARD_SEC_CONTACT","")
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",contact):
            return "contact required", []
        agent += " "+contact
        url = "https://data.sec.gov/submissions/CIK%010d.json"%ISSUERS[name.split()[1]][0]
    else:
        url = URLS[name]
        if name=="GDELT":
            params = dict(query='(Nasdaq OR "Federal Reserve" OR semiconductor) sourcelang:english',
                          mode="artlist",format="json",timespan="1h",maxrecords=20,sort="datedesc")
    try:
        async with asyncio.timeout(12), httpx.AsyncClient(timeout=8,trust_env=False) as client:
            async with client.stream("GET",url,params=params or None,headers={"User-Agent":agent}) as r:
                if r.status_code!=200:
                    return "HTTP "+str(r.status_code),[]
                raw = bytearray()
                async for chunk in r.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw)>3000000:
                        raise ValueError("Too large")
        result = parse(name,bytes(raw),datetime.now(timezone.utc))
        return ("available" if result else "no usable entries"),result
    except Exception as exc:
        return type(exc).__name__,[]
