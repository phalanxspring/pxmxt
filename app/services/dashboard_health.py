"""Read-only connection diagnostics. No brokerage data, orders or inference."""
import asyncio
import os
import ssl
from datetime import datetime, timezone
from ipaddress import IPv4Address, IPv4Network
from time import monotonic

import httpx


async def _schwab():
    _, writer = await asyncio.open_connection(
        "api.schwabapi.com", 443, ssl=ssl.create_default_context(),
        server_hostname="api.schwabapi.com",
    )
    writer.close()
    return "reachable"


async def _qwen():
    host = os.getenv("DASHBOARD_QWEN_HOST")
    if not host:
        return "not_configured"
    address = IPv4Address(host)
    if not any(address in IPv4Network(net) for net in (
            "192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12", "127.0.0.0/8")):
        return "not_configured"
    async with httpx.AsyncClient(timeout=2, trust_env=False, follow_redirects=False) as client:
        response = await client.get(f"http://{address}:1234/v1/models")
        response.raise_for_status()
        models = response.json()["data"]
        return "listed" if any(m["id"] == "qwen/qwen3-14b" for m in models) else "not_listed"


async def _probe(check):
    try:
        return await asyncio.wait_for(check(), timeout=3)
    except (OSError, TimeoutError, httpx.HTTPError, ValueError, KeyError, TypeError):
        return "unavailable"


_lock = asyncio.Lock()
_last = None
_until = 0.0


async def connections():
    """Share checks briefly across authenticated tabs on this process."""
    global _last, _until
    async with _lock:
        if _last is None or monotonic() >= _until:
            schwab, qwen = await asyncio.gather(_probe(_schwab), _probe(_qwen))
            _last = dict(schwab=schwab, qwen=qwen, node="responding",
                         checked_at=datetime.now(timezone.utc).isoformat())
            _until = monotonic() + 15
        return _last
