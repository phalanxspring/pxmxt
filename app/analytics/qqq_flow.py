"""QQQ equity events only. No broker-confirmed aggressor side is assumed."""
from bisect import bisect_left
from datetime import datetime
import math
import re


def nanos(value):
    match = re.fullmatch(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?Z",value)
    if not match:
        raise ValueError("UTC timestamp required")
    return int(datetime.fromisoformat(match[1]+"+00:00").timestamp())*10**9+int((match[2] or "").ljust(9,"0"))


def positive(*values):
    return all(type(v) in (int,float) and 0<v<1e12 for v in values)


def depth(points):
    """Best-level OFI in source size units. Reject crossed or unordered books."""
    if not points:
        return None
    ofi = replenish = 0
    previous = None
    for point in points:
        at,bid,ask,b,a = point
        if not positive(*point) or bid>=ask:
            raise ValueError("Invalid book")
        if previous:
            t,p,q,x,y = previous
            if at<t:
                raise ValueError("Book time reversal")
            ofi += b*(bid>=p)-x*(bid<=p)-a*(ask<=q)+y*(ask>=q)
            replenish += max(0,b-x)*(bid==p)+max(0,a-y)*(ask==q)
        previous = point
    return dict(imbalance=round((b-a)/(b+a),4),ofi=ofi if len(points)>1 else None,
                replenished=replenish,withdrawal=round(1-(a+b)/sum(points[0][-2:]),4),
                spread=round(ask-bid,5),updates=len(points))


def clustering(times, start, end):
    """Test fixed Hawkes kernels against a Poisson clock on the second half."""
    mid = (start+end)//2
    n = bisect_left(times,mid)
    if min(n,len(times)-n)<30:
        return None
    rate = n/((mid-start)/1e9)
    def gain(branch):
        last = start
        excitation = score = 0.
        for t in times+[end]:
            elapsed = (t-last)/1e9
            if t>=mid:
                duration = (t-max(mid,last))/1e9
                score += branch*rate*duration-excitation*math.exp(-max(0,mid-last)/1e9)*(1-math.exp(-duration))
            excitation *= math.exp(-elapsed)
            if mid<=t<end:
                score += math.log(1-branch+excitation/rate)
            excitation += branch
            last = t
        return round(score/(len(times)-n),5)
    return dict(weak=gain(.2),strong=gain(.5))


def historical(trades, quotes, start, end):
    """One complete SIP window [start,end) UTC nanoseconds. Classify at touch only."""
    if end<=start:
        raise ValueError("Invalid window")
    book, stamps, times = [], [], []
    for q in quotes:
        t = nanos(q["t"])
        if start<=t<end:
            if stamps and t<stamps[-1]:
                raise ValueError("Unsorted quotes")
            stamps.append(t)
            book.append((t/1e9,q["bp"],q["ap"],q["bs"],q["as"]))
    if not book:
        raise ValueError("Missing quotes")
    valid = [p for p in book if positive(*p) and p[1]<p[2]]
    if not valid:
        raise ValueError("No valid book")
    buy = sell = unknown = running = signed = 0
    buckets, seen, prices = [],set(),[]
    for r in trades:
        t = nanos(r["t"])
        if not start<=t<end:
            continue
        ident = (r["x"],r["i"],t)
        if ident in seen or times and t<times[-1]:
            raise ValueError("Duplicate or unsorted trades")
        seen.add(ident)
        p,s = r["p"],r["s"]
        if not positive(p,s) or type(s) is not int or s>10000000:
            raise ValueError("Invalid print")
        times.append(t)
        prices.append(p)
        i = bisect_left(stamps,t)-1
        side = 0
        if i>=0 and t-stamps[i]<=10**9 and set(r.get("c") or []) <= {"@","I","F"}:
            _,bid,ask,b,a = book[i]
            if positive(bid,ask,b,a) and bid<ask:
                side = 1 if p==ask else -1 if p==bid else 0
        buy += s*(side==1)
        sell += s*(side==-1)
        unknown += s*(side==0)
        if side:
            while s:
                part = min(10000-running,s)
                running += part
                signed += side*part
                s -= part
                if running==10000:
                    buckets.append(abs(signed)/10000)
                    running = signed = 0
    if not times:
        raise ValueError("Missing trades")
    coverage = (buy+sell)/(buy+sell+unknown)
    move = prices[-1]/prices[0]-1
    pressure = (buy-sell)/(buy+sell) if coverage>=.6 else None
    return dict(trades=len(times),quotes=len(book),book=depth(valid),invalid=len(book)-len(valid),
                coverage=round(coverage,4),unknown=unknown,delta=buy-sell,pressure=pressure,
                buckets=len(buckets),vpin=sum(buckets)/len(buckets) if len(buckets)>=5 and coverage>=.6 else None,
                hawkes=clustering(times,start,end),move=move,
                absorption=abs(pressure)>.3 and abs(move)<.0005 if pressure is not None else None,
                acceleration=len(times)-2*bisect_left(times,(start+end)//2))


def sweep(book,quantity=5):
    """Visible five-level option round-trip friction in USD for standard contracts."""
    if type(quantity) is not int or not 1<=quantity<=100:
        raise ValueError("Invalid size")
    cost = 0
    for side,key,sign in (("ASKS","ASK_PRICE",1),("BIDS","BID_PRICE",-1)):
        remaining = quantity
        previous = None
        for level in book[side][:5]:
            price,size = level[key],level["TOTAL_VOLUME"]
            if (not positive(price,size) or type(size) is not int or
                    previous is not None and sign*(price-previous)<=0):
                return None
            previous = price
            take = min(size,remaining)
            cost += sign*take*price
            remaining -= take
            if not remaining:
                break
        if remaining:
            return None
    return round(cost*100,2) if cost>0 else None
