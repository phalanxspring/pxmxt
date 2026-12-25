"""One-contract /NQ vertical paper replay. No broker or order dependencies.

JSON lines contain synchronized top-of-book observations. Prices and gross
results are in index points. A quote crossing is a scenario, never a receipt.
"""
from collections import deque
from dataclasses import dataclass
import json
import math
import re
import sys


@dataclass(frozen=True)
class Vertical:
    future: str
    expiry: float
    right: str
    short: float
    long: float

    def __post_init__(self):
        if not re.fullmatch(r"/NQ[HMUZ][0-9]{2}", self.future):
            raise ValueError("Expected dated /NQ")
        if self.right not in ("put", "call") or not all(
            math.isfinite(v) and v > 0 for v in (self.short, self.long, self.expiry)
        ) or self.direction * (self.short - self.long) <= 0:
            raise ValueError("Expected credit vertical")

    @property
    def direction(self):
        return 1 if self.right == "put" else -1


@dataclass(frozen=True)
class Quote:
    at: float
    bid: float
    ask: float
    bid_size: int
    ask_size: int
    realtime: bool

    def usable(self, now):
        return (self.realtime is True and 0 <= now-self.at <= 1
                and 0 < self.bid <= self.ask < math.inf
                and all(type(n) is int and n > 0 for n in (self.bid_size, self.ask_size)))


COST = 1.0  # Round-trip allowance in spread points, beyond crossing both books.


class Replay:
    """One spread per replay. Three consecutive prices establish momentum."""

    def __init__(self, spread, *, latency=0.25):
        if not math.isfinite(latency) or latency < 0:
            raise ValueError("Invalid simulated latency")
        self.latency = latency
        self.entry_signal = self.exit_signal = None
        self.spread = spread
        self.prices = deque(maxlen=3)
        self.opened = self.trigger = self.last = None
        self.done = False
        self.debits = deque(maxlen=4096)
        self.last_books = None
        self.underwater = False

    def recovering(self, now, debit, remaining, deficit):
        # Require actual tightening over a recent 3–5 second interval.
        # The observed pace must cover the deficit before the hard cutoff.
        while self.debits and self.debits[0][0] < now-5:
            self.debits.popleft()
        if not self.debits:
            return False
        t, previous = self.debits[0]
        return (now-t >= 3 and debit < previous and debit <= self.debits[-1][1]
                and (previous-debit)*remaining >= deficit*(now-t))


    def step(self, now, future=None, short=None, long=None):
        event = self._observe(now, future, short, long)
        if self.trigger and self.exit_signal is None:
            self.exit_signal = now
        if event == "waiting":
            self.entry_signal = None
        return event

    def _observe(self, now, future, short, long):
        if not math.isfinite(now) or (self.last is not None and now <= self.last):
            raise ValueError("Non-increasing replay clock")
        gap = self.last is not None and now-self.last > 1
        self.last = now
        if self.done:
            return "finished"
        if now >= self.spread.expiry:
            self.done = True
            return "unresolved expiry" if self.opened else "expired"
        fresh = future and future.usable(now)
        if fresh:
            mid = (future.bid+future.ask)/2
            if self.prices and future.at-self.prices[-1][0] > 1:
                self.prices.clear()
            if not self.prices or future.at > self.prices[-1][0]:
                self.prices.append((future.at, mid))
            elif future.at < self.prices[-1][0] or mid != self.prices[-1][1]:
                fresh = False
        d = self.spread.direction
        if self.opened and not self.trigger:
            start, entry, credit = self.opened
            if now-start >= 180:
                self.trigger = "hard timeout"
            elif gap or not fresh:
                self.trigger = "feed gap"
            elif d*(mid-entry) <= -10:
                self.trigger = "stop"
            elif len(self.prices)>=2 and d*(mid-self.prices[-2][1]) < 0:
                self.trigger = "reversal"
        if not (short and long and short.usable(now) and long.usable(now)):
            if self.opened:
                self.trigger = self.trigger or "feed gap"
                return "exit pending"
            return "waiting"
        if self.last_books and (short.at < self.last_books[0] or long.at < self.last_books[1]):
            if self.opened:
                self.trigger = self.trigger or "out of order"
                return "exit pending"
            return "waiting"
        if abs(short.at-long.at) > .25:
            if self.opened:
                self.trigger = self.trigger or "unsynchronized"
                return "exit pending"
            return "waiting"
        self.last_books = short.at, long.at
        debit = short.ask-long.bid
        width = abs(self.spread.short-self.spread.long)
        if not 0 <= debit <= width:
            if self.opened:
                self.trigger = self.trigger or "invalid market"
                return "exit pending"
            return "waiting"
        if self.opened:
            start, entry, credit = self.opened
            if min(short.at,long.at) <= start:
                return "exit pending" if self.trigger else "holding"
            net = credit-debit-COST
            elapsed = now-start
            if not self.trigger:
                if debit <= .70*credit+1e-10 and net >= -1e-10:
                    self.trigger = "target"
                elif net > 1e-10:
                    self.trigger = "net profit"
                elif self.underwater and net >= -1e-10:
                    self.trigger = "net recovery"
                elif elapsed >= 60:
                    if net >= -1e-10:
                        self.trigger = "net recovery"
                    elif not self.recovering(now, debit, 180-elapsed, -net):
                        self.trigger = "insufficient recovery"
            if not self.trigger:
                self.underwater |= net < -1e-10
                self.debits.append((now, debit))
                return "extended" if elapsed >= 60 else "holding"
            if self.latency and (self.exit_signal is None or
                                 min(short.at,long.at) < self.exit_signal+self.latency):
                return "exit pending"
            self.done = True
            return dict(event="paper exit", delay=now-(self.exit_signal if self.exit_signal is not None else now), reason=self.trigger, debit=debit,
                        gross_points=credit-debit, net_points=net, cost=COST, seconds=now-start)
        credit = short.bid-long.ask
        if (not fresh or len(self.prices)<3 or self.spread.expiry-now <= 180
                or not COST < credit < width or d*(mid-self.spread.short)<=0):
            return "waiting"
        a,b,c = (d*p for _,p in self.prices)
        if a < b < c:
            if self.latency:
                if self.entry_signal is None or now-self.entry_signal > 1:
                    self.entry_signal = now
                if min(future.at,short.at,long.at) < self.entry_signal+self.latency:
                    return "entry pending"
            self.underwater = debit+COST > credit
            self.opened = now,mid,credit
            return dict(event="paper entry", credit=credit, target=.7*credit)
        return "waiting"


def replay(lines):
    spread = Vertical(**json.loads(next(lines)))
    engines = {"instant":Replay(spread, latency=0), "delayed":Replay(spread)}
    for line in lines:
        row = json.loads(line)
        books = [Quote(**row[k]) if row.get(k) else None for k in ("future","short","long")]
        yield {"now":row["now"], **{k:e.step(row["now"], *books) for k,e in engines.items()}}
    for name,engine in engines.items():
        if engine.opened and not engine.done:
            yield {name:"unresolved at end of replay"}


if __name__ == "__main__":
    for event in replay(sys.stdin):
        print(json.dumps(event))
