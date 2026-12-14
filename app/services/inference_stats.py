"""Bounded process-local inference telemetry, without prompts or responses."""
from collections import Counter, deque
from math import ceil
from threading import Lock
from time import perf_counter, time

_guard = Lock()
_samples = deque(maxlen=256)
_active = 0


async def measured(send, endpoint, request):
    global _active
    name = request.get("response_format",{}).get("json_schema",{}).get("name","other")
    start = perf_counter()
    with _guard:
        _active += 1
    tokens,ok = 0,False
    try:
        response = await send(endpoint,request)
        value = response["choices"][0]["message"]["content"]
        count = (response.get("usage") or {}).get("completion_tokens")
        if type(count) is int and count>0:
            tokens = count
        ok = isinstance(value,str) and bool(value.strip())
        return value
    finally:
        with _guard:
            _active -= 1
            _samples.append((name,perf_counter()-start,tokens,ok,time()))


def report():
    with _guard:
        rows,active = list(_samples),_active
    times = sorted(r[1] for r in rows)
    seconds = sum(r[1] for r in rows if r[2])
    return dict(active=active, calls=len(rows), failed=sum(not r[3] for r in rows),
                last=rows[-1][-1] if rows else None, types=dict(Counter(r[0] for r in rows)),
                p95=round(times[ceil(.95*len(rows))-1],2) if rows else None,
                rate=round(sum(r[2] for r in rows)/seconds,1) if seconds else None)
