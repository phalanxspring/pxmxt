"""Local quote replay, never a subscription. Trusted contract master required."""
from dataclasses import dataclass
import json
import math
import sys

from app.analytics.nq_scalp import COST, Quote, Replay, Vertical


@dataclass(frozen=True)
class Leg:
    symbol: str
    future: str
    expiry: float
    right: str
    strike: float

    def __post_init__(self):
        if not self.symbol or self.right not in ("put","call") or not all(
                math.isfinite(v) and v>0 for v in (self.strike,self.expiry)):
            raise ValueError("Invalid option metadata")


def candidates(now, future, spot, contracts, books):
    """Select at most one out-of-the-money pair per right by displayed friction."""
    if not spot or not spot.usable(now):
        return []
    if len(contracts)>64 or len({x.symbol for x in contracts})!=len(contracts):
        raise ValueError("Ambiguous or excessive chain")
    choices={}
    for sell in contracts:
        if sell.future!=future or sell.expiry-now<=180:
            continue
        side=1 if sell.right=="put" else -1
        if side*((spot.ask+spot.bid)/2-sell.strike)<=0:
            continue
        for buy in contracts:
            width=side*(sell.strike-buy.strike)
            if (width<=0 or buy.future!=sell.future or buy.expiry!=sell.expiry
                    or buy.right!=sell.right):
                continue
            a,b=books.get(sell.symbol),books.get(buy.symbol)
            if not (a and b and a.usable(now) and b.usable(now)):
                continue
            times=[spot.at,a.at,b.at]
            if max(times)-min(times)>.25:
                continue
            credit=a.bid-b.ask
            debit=a.ask-b.bid
            if not COST<credit<=debit<=width:
                continue
            score=((debit-credit+COST)/credit,width-credit,sell.symbol,buy.symbol)
            if sell.right not in choices or score<choices[sell.right][0]:
                choices[sell.right]=(score,sell,buy)
    return [(x,y) for _,x,y in choices.values()]


def study(lines):
    header=json.loads(next(lines))
    future=header["future"]
    contracts=[Leg(**row) for row in header["contracts"]]
    previous=None
    trials={}
    for line in lines:
        row=json.loads(line)
        now=row["now"]
        if not math.isfinite(now) or previous is not None and now<=previous:
            raise ValueError("Invalid clock")
        previous=now
        books={k:Quote(**v) for k,v in row["books"].items() if v}
        spot=books.get(future)
        for sell,buy in candidates(now,future,spot,contracts,books):
            if sell.right not in trials:
                spread=Vertical(future,sell.expiry,sell.right,sell.strike,buy.strike)
                trials[sell.right]=(sell.symbol,buy.symbol,
                    [Replay(spread,latency=ms/1000) for ms in (0,100,250,500,1000)])
        for right,(short,long,engines) in trials.items():
            for engine in engines:
                if engine.done:
                    continue
                event=engine.step(now,spot,books.get(short),books.get(long))
                if event=="unresolved expiry":
                    yield dict(right=right,ms=int(1000*engine.latency),event="unresolved")
                if isinstance(event,dict):
                    yield dict(right=right,short=short,long=long,at=now,ms=int(1000*engine.latency),**event)
    for right,(_,_,engines) in trials.items():
        for engine in engines:
            if not engine.done or engine.opened is None:
                yield dict(right=right,ms=int(1000*engine.latency),
                           event="unresolved" if engine.opened else "no entry")


if __name__=="__main__":
    for result in study(sys.stdin):
        print(json.dumps(result,allow_nan=False))
