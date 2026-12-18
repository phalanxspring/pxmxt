"""Last-resort GDELT GKG headlines from fixed HTTPS quarter-hour files."""
import asyncio
from datetime import timedelta
from html import unescape
import io
import re
import zipfile

import httpx

BASE = "https://data.gdeltproject.org/gdeltv2/"
LIMIT = 10 * 1024**2
MATCH = re.compile(r"\b(?:nasdaq|federal reserve|semiconductors?)\b", re.I)


def titles(raw, stamp):
    name = stamp.strftime("%Y%m%d%H%M%S")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        info, = archive.infolist()
        if (info.filename != name+".gkg.csv" or info.file_size > 48*1024**2
                or info.compress_type not in (zipfile.ZIP_DEFLATED,zipfile.ZIP_STORED)):
            raise ValueError("Unexpected GKG archive")
        rows = []
        seen = set()
        with archive.open(info) as content:
            for line in content:
                if len(line)>512000:
                    continue
                fields = line.split(b"\t",26)
                if len(fields)!=27 or fields[1]!=name.encode() or fields[2]!=b"1":
                    continue
                title = fields[26].partition(b"<PAGE_TITLE>")[2]
                title, end, _ = title.partition(b"</PAGE_TITLE>")
                if not end or len(title)>2048:
                    continue
                text = " ".join(unescape(title.decode("utf-8","replace")).split())[:180]
                if not MATCH.search(text) or text.casefold() in seen:
                    continue
                seen.add(text.casefold())
                rows.append(dict(title=text,at=stamp.timestamp(),
                                 domain=fields[3].decode("ascii","ignore")[:80]))
                if len(rows)==20:
                    break
        return rows


async def recent(client, now):
    quarter = now.replace(minute=now.minute//15*15,second=0,microsecond=0)
    for delta in (0,15,30):
        stamp = quarter-timedelta(minutes=delta)
        url = BASE+stamp.strftime("%Y%m%d%H%M%S.gkg.csv.zip")
        async with client.stream("GET",url) as response:
            if response.status_code==404:
                continue
            response.raise_for_status()
            raw = bytearray()
            async for chunk in response.aiter_bytes():
                raw.extend(chunk)
                if len(raw)>LIMIT:
                    raise ValueError("GKG archive too large")
        rows = await asyncio.to_thread(titles,raw,stamp)
        return ("available" if rows else "no matching titles"),rows
    return "no recent archive",[]


async def fetch(now):
    try:
        async with asyncio.timeout(20), httpx.AsyncClient(timeout=8,trust_env=False) as client:
            return await recent(client,now)
    except Exception as exc:
        return type(exc).__name__,[]
