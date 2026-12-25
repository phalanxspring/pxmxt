"""One bounded read-only options book subscription per worker, during fresh scans."""
import asyncio
from weakref import WeakSet
from datetime import datetime, timezone
import json
from pathlib import Path
from threading import BoundedSemaphore
from types import SimpleNamespace

shared = None
clients = WeakSet()
_slot = BoundedSemaphore(1)
TRADE_FILE = Path.home()/".config/pxmxt-paper/signed-trades.json"


def signed_trades(names, at):
    """Optional trailing-minute classified contract counts, supplied locally."""
    if not TRADE_FILE.is_file():
        return {}
    with TRADE_FILE.open("rb") as f:
        raw = f.read(262145)
    if len(raw)>262144:
        return {}
    entries = json.loads(raw)
    result = {}
    for name in names:
        row = entries.get(name)
        if not row:
            continue
        end = datetime.fromisoformat(row["as_of"])
        counts = [row["buy"], row["sell"]]
        if (end.tzinfo and 0 <= (at-end).total_seconds() <= 30
                and all(type(x) is int and 0<=x<=10**10 for x in counts)):
            result[name] = counts
    return result


def _preferences():
    from app.data.providers.schwab_auth import get_schwab_client
    from app.data.providers.schwab_auth_state import require_usable_client
    from app.data.providers.schwab_concurrency import schwab_request_lock
    client = get_schwab_client()
    with schwab_request_lock():
        require_usable_client(client)
        response = client.get_user_preferences()
        response.raise_for_status()
        # Expose only the streaming metadata and access token to the SDK.
        info = response.json()["streamerInfo"]
        token = client.token_metadata.token["access_token"]
    return SimpleNamespace(get_user_preferences=lambda: SimpleNamespace(
        status_code=200, json=lambda: {"streamerInfo":info}),
        token_metadata=SimpleNamespace(token={"access_token":token}))


class Depth:
    def __init__(self):
        self.task = None
        self.names = ()
        self.books = {}

    def receive(self, message):
        for entry in message.get("content",[]):
            try:
                symbol = entry.get("key") or entry.get("SYMBOL")
                if symbol not in self.names:
                    continue
                sizes = []
                for side in ("BIDS","ASKS"):
                    levels = [level["TOTAL_VOLUME"] for level in entry[side][:5]]
                    if not levels or any(type(n) is not int or n<0 for n in levels):
                        raise ValueError
                    sizes.append(sum(levels))
                self.books[symbol] = (datetime.fromtimestamp(entry["BOOK_TIME"]/1000,timezone.utc), sizes)
            except (ValueError, KeyError, TypeError, OverflowError, OSError):
                continue

    def sample(self, names, at):
        self.names = tuple(sorted(names))
        clients.add(self)
        if shared is not None:
            return {k:v for k,(ts,v) in shared.books.items() if k in names and 0<=(at-ts).total_seconds()<=15}
        if self.task is None or (isinstance(self.task,asyncio.Task) and self.task.done()):
            self.task = asyncio.create_task(self.listen())
        return {k:v for k,(ts,v) in self.books.items() if k in names and 0<=(at-ts).total_seconds()<=15}

    async def listen(self):
        if not _slot.acquire(blocking=False):
            return
        stream = None
        try:
            from schwab.streaming import StreamClient
            stream = StreamClient(await asyncio.to_thread(_preferences))
            stream.add_options_book_handler(self.receive)
            await asyncio.wait_for(stream.login({"open_timeout":4,"close_timeout":1}),6)
            subscribed = ()
            while self.names:
                if self.names != subscribed:
                    subscribed = self.names
                    await asyncio.wait_for(stream.options_book_subs(list(subscribed)),4)
                try:
                    await asyncio.wait_for(stream.handle_message(),1)
                except asyncio.TimeoutError:
                    continue
        except Exception:
            # Entitlements and stream outages must not block the scan.
            self.books.clear()
        finally:
            try:
                if stream and stream._socket is not None:
                    await stream._socket.close()
            finally:
                _slot.release()

    async def close(self):
        clients.discard(self)
        self.names = ()
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task,return_exceptions=True)
            self.task = None
        self.books.clear()
