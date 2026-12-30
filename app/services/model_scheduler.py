"""Priority admission to a private model host. Two calls, only one background."""
import asyncio
from contextlib import asynccontextmanager
from collections import Counter
import heapq
import itertools
import os
from time import monotonic, time

PRIORITY = {"position_review":0,"assistant":1,"stress":1,"comparison":2,"brief":3,
            "analyst":4,"challenge":4,"arbitration":4,"committee":4,"hypothesis":5,"backfill":6,"news":3,"news_replay":6,"history_review":6}
BACKGROUND_POWER = frozenset({"news", "news_replay", "backfill", "history_review"})
DEFAULT = "qwen/qwen3-14b"


def model_for(name, default=DEFAULT):
    if name in {"analyst","challenge","arbitration","hypothesis","committee","benchmark","backfill"}:
        return os.getenv("DASHBOARD_RESEARCH_MODEL") or default
    return default


class Scheduler:
    capacity = 2

    def __init__(self):
        self.pending = []
        self.active = Counter()
        self.serial = itertools.count()
        self.rejected = 0
        self.power_lock = None
        self.last_foreground = time()  # Restart begins a fresh protected interval.
        self.last_request = self.last_interactive = 0

    def drain(self):
        while self.pending and self.active.total()<self.capacity:
            priority,serial,name,when,ready = self.pending[0]
            if priority>=3 and any(k>=3 and n for k,n in self.active.items()):
                return
            heapq.heappop(self.pending)
            if not ready.cancelled():
                self.active[priority] += 1
                ready.set_result(True)

    @asynccontextmanager
    async def reserve(self,name):
        priority = PRIORITY.get(name,4)
        # In hosted mode all admitted and waiting requests share the NAS shutdown interlock.
        if self.power_lock is None:
            async with self._admit(name,priority):
                yield
            return
        import fcntl
        with self.power_lock.open("a") as lock:
            try:
                fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
            except BlockingIOError:
                self.last_request=time()
                if priority<=1:
                    self.last_interactive=self.last_request
                raise RuntimeError("Power transition in progress") from None
            try:
                async with self._admit(name,priority):
                    yield
            finally:
                # Record completion before releasing the shared shutdown interlock.
                if name not in BACKGROUND_POWER:
                    self.last_foreground = time()
                os.utime(lock.fileno(),None)

    @asynccontextmanager
    async def _admit(self,name,priority):
        self.last_request = time()
        if priority <= 1:
            self.last_interactive = self.last_request
        if len(self.pending)>=(16 if priority<=1 else 12):
            self.rejected += 1
            raise RuntimeError("Inference queue full")
        ready = asyncio.get_running_loop().create_future()
        entry = (priority,next(self.serial),name,monotonic(),ready)
        heapq.heappush(self.pending,entry)
        self.drain()
        try:
            await ready
            yield
        finally:
            if entry in self.pending:
                self.pending.remove(entry)
                heapq.heapify(self.pending)
            elif not ready.cancelled():
                self.active[priority] -= 1
            self.drain()

    def status(self):
        return dict(active=self.active.total(),waiting=len(self.pending),rejected=self.rejected,
                    oldest=round(max((monotonic()-r[3] for r in self.pending),default=0),2),
                    queue=dict(Counter(r[2] for r in self.pending)),interactive=DEFAULT,
                    research=model_for("analyst"))


scheduler = Scheduler()
