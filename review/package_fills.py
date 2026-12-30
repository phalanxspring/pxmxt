"""Post-close displayed-size sensitivities, independent of the paper simulator."""
from collections import Counter
from math import floor

from review.qqq_audit import price
from review.qqq_edge import finite


def consume(legs, snapshot, opening, after, until, wanted, used, ahead):
    """A package consumes the same number of units on every leg or none."""
    at, quotes, missing = snapshot
    if not finite(at) or not after < at < until or wanted <= 0:
        return 0, 0.
    books, keys = {}, []
    available = wanted
    try:
        for name, side in legs:
            stamp, bid, ask, bs, az = quotes[name]
            if (name in missing or not all(map(finite, (stamp,bid,ask,bs,az)))
                    or not after < stamp <= at or at-stamp >= 1 or not 0 < bid < ask
                    or min(bs,az)<1 or int(bs)!=bs or int(az)!=az):
                return 0, 0.
            buying = (side == 1) == opening
            size = int(az if buying else bs)
            key = (name, buying, ask if buying else bid)
            # A refreshed timestamp alone is not evidence of replenishment.
            remaining = size - ahead - used[key]
            available = min(available, remaining)
            books[name] = stamp,bid,ask,remaining
            keys.append(key)
        if available <= 0 or len(books)!=len(legs):
            return 0, 0.
        times = [q[0] for q in books.values()]
        if max(times)-min(times)>.25:
            return 0, 0.
        cash,_,fee,impact = price(legs,books,opening,after,at)
    except (ValueError, KeyError, TypeError, OverflowError):
        return 0, 0.
    for key in keys:
        used[key] += available
    return available, round((cash-fee-impact)*available,2)


def replay(rows, lookup, lots, ahead, close):
    """Replay in capture order with shared depth within each independent arm."""
    events = []
    for i,r in enumerate(rows):
        x = r["x"]
        for opening,anchor,limit in (
            (True,r["entered"]-x["entry_delay"],min(r["entered"],x["trigger"],close-1200)),
            (False,x["trigger"],min(r["closed"],close))):
            after = anchor+.25
            end = min(limit+.000001,anchor+15)
            for second in range(floor(after),floor(end)+1):
                events.append((second,anchor,i,opening,after,end))
    opened, exited, cash = Counter(), Counter(), Counter()
    used = Counter()
    for second,_,i,opening,after,end in sorted(events):
        wanted = lots-opened[i] if opening else opened[i]-exited[i]
        if wanted<=0:
            continue
        snapshot = lookup(second)
        if not snapshot or not finite(snapshot[0]) or not second<=snapshot[0]<second+1:
            continue
        n,flow = consume(rows[i]["x"]["legs"],snapshot,opening,after,end,wanted,used,ahead)
        (opened if opening else exited)[i] += n
        cash[i] += flow
    complete = [i for i in range(len(rows)) if opened[i] and opened[i]==exited[i]]
    return dict(lots=lots, ahead=ahead, orders=len(rows), opened=sum(opened.values()),
                partial=sum(0<opened[i]<lots for i in range(len(rows))),
                no_entry=sum(not opened[i] for i in range(len(rows))),
                unpriced=sum(opened.values())-sum(exited.values()), matched=len(complete),
                net=round(sum(cash[i] for i in complete),2) if complete else None,
                control=round(sum(rows[i]["net"]*opened[i] for i in complete),2) if complete else None)
