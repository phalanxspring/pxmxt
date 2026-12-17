"""Offline QQQ research. Full-session outcomes never enter same-day predictors."""
from collections import defaultdict
from math import ceil, floor, log, sqrt
from statistics import mean, NormalDist

from app.market_time import EXCHANGE_TIMEZONE

WARMUP = 20
NORMAL = NormalDist()


def observations(bars, close):
    """Forecast after each completed bar, including only subsequent bars in the path."""
    prices = [b["close"] for b in bars]
    squares = 0
    for i in range(1,len(bars)-1):
        spot = prices[i]
        squares += log(spot/prices[i-1])**2
        if i<5:
            continue
        at = bars[i]["timestamp"].astimezone(EXCHANGE_TIMEZONE)
        clock = (at.hour*60+at.minute+5)
        window = f"{clock//60:02}:{clock%60:02}"
        sigma = sqrt(squares/i)
        remaining = len(bars)-i-1
        change = spot/prices[i-3]-1
        trend = "up" if change>=.001 else "down" if change<=-.001 else "flat"
        prior = prices[i-3]/prices[i-5]-1
        turn = (trend=="up" and prior<=-.001) or (trend=="down" and prior>=.001)
        vol = "high" if sigma>=.0015 else "normal"
        future = bars[i+1:]
        high = max(b["high"] for b in future)
        low = min(b["low"] for b in future)
        for direction,side in ((1,"call"),(-1,"put")):
            for distance in (.0025,.005,.01):
                raw = spot*(1+direction*distance)
                strike = ceil(raw) if direction==1 else floor(raw)
                if strike<=0:
                    continue
                scale = max(sigma*sqrt(remaining),1e-6)
                baseline = NORMAL.cdf(direction*log(strike/spot)/scale)
                yield dict(window=window,side=side,distance=distance,trend=trend,turn=turn,
                    vol=vol,sigma=sigma,spot=spot,strike=strike,baseline=baseline,
                    touched=max(high,close)>=strike if direction==1 else min(low,close)<=strike,
                    safe=direction*(close-strike)<=0,change=close/spot-1,
                    reversed=bool(trend!="flat" and (close/spot-1)*change<0))


def walk_forward(days, peers=None):
    """Expanding window. Fit on prior dates, freeze predictions, then observe labels."""
    counts = defaultdict(lambda:[0,0,0])
    windows = defaultdict(lambda:[0,0,0])
    tests = []
    selected = []
    cross = defaultdict(lambda:[0,0])
    matched = defaultdict(list)
    peers = peers or {}
    cases = []
    previous = ""
    for index,(day,bars,close) in enumerate(days):
        if day<=previous:
            raise ValueError("Unordered history")
        previous = day
        batch = []
        changes = {}
        for name, series in peers.get(day,{}).items():
            if len(series)!=len(bars) or any(x["timestamp"]!=y["timestamp"] for x,y in zip(series,bars)):
                continue
            changes[name] = {}
            for i in range(5,len(series)-1):
                at = bars[i]["timestamp"].astimezone(EXCHANGE_TIMEZONE)
                mins = at.hour*60+at.minute+5
                changes[name][f"{mins//60:02}:{mins%60:02}"] = series[i]["close"]/series[i-3]["close"]-1
        updates = []
        for row in observations(bars,close):
            key = (row["window"],row["side"],row["distance"],row["trend"],row["vol"])
            n,safe,touch = counts[key]
            forecast = (safe+10*row["baseline"])/(n+10)
            risk = (touch+1)/(n+2)
            row.update(n=n,prior_failures=n-safe,forecast=forecast,breach=risk,day=day)
            batch.append((row,key))
            if row["distance"]==.005:
                moves = {s:values[row["window"]] for s,values in changes.items()}
                if set(moves)=={"SPY","IWM","TLT","SMH"}:
                    moves["combined"] = (moves["SPY"]+moves["IWM"]+moves["SMH"]-moves["TLT"])/4
                for name,move in moves.items():
                    state = 1 if move>=.001 else -1 if move<=-.001 else 0
                    k = (name,row["window"],row["side"],row["trend"],state)
                    m,wins = cross[k]
                    augmented = (wins+20*forecast)/(m+20)
                    if index>=WARMUP:
                        matched[name].append((day,(forecast-row["safe"])**2,(augmented-row["safe"])**2))
                    updates.append((k,row["safe"]))
        for k,ok in updates:
            cross[k][0]+=1
            cross[k][1]+=ok
        if index>=WARMUP:
            tests.extend(r for r,_ in batch)
            # Same target distance for every candidate, no search over realized P/L.
            for side in ("call","put"):
                eligible = []
                for r,_ in batch:
                    if r["side"]!=side or r["distance"]!=.005 or r["window"] not in (
                            "10:00","11:00","12:00","13:00","14:00","15:00"):
                        continue
                    n,ok,hits = windows[side,r["window"]]
                    if n>=WARMUP:
                        eligible.append(((ok-hits)/n,r))
                if eligible:
                    picked = max(eligible,key=lambda x:x[0])[1]
                    selected.append(picked)
                    if not picked["safe"] or picked["reversed"]:
                        cases.append(picked)
        for r,key in batch:
            c = counts[key]
            c[0]+=1
            c[1]+=r["safe"]
            c[2]+=r["touched"]
            if r["distance"]==.005:
                w = windows[r["side"],r["window"]]
                w[0]+=1
                w[1]+=r["safe"]
                w[2]+=r["touched"]

    def metrics(group):
        if not group:
            return None
        return dict(n=len(group),days=len({r["day"] for r in group}),
            safe=mean(r["safe"] for r in group),touched=mean(r["touched"] for r in group),
            predicted=mean(r["forecast"] for r in group),
            brier=mean((r["forecast"]-r["safe"])**2 for r in group),
            baseline=mean((r["baseline"]-r["safe"])**2 for r in group),
            breach_brier=mean((r["breach"]-r["touched"])**2 for r in group))

    bands = defaultdict(list)
    times = defaultdict(list)
    for r in tests:
        bands[r["side"],r["distance"]].append(r)
        if r["distance"]==.005 and r["window"].endswith(":00"):
            times[r["side"],r["window"]].append(r)
    directional = [r for r in tests if r["side"]=="call" and r["distance"]==.005 and r["trend"]!="flat"]
    comparison = []
    for name,scores in sorted(matched.items()):
        by_day = defaultdict(list)
        for d,base,aug in scores:
            by_day[d].append(base-aug)
        changes = [mean(day_scores) for day_scores in by_day.values()]
        comparison.append(dict(name=name,n=len(scores),days=len(changes),improved=sum(v>0 for v in changes),
            alone=mean(b for _,b,_ in scores),augmented=mean(a for _,_,a in scores)))
    calibration = []
    for lo in range(0,100,10):
        rows = [r for r in tests if min(9,int(10*r["forecast"]))*10==lo]
        if rows:
            calibration.append(dict(lower=lo,n=len(rows),predicted=mean(r["forecast"] for r in rows),
                                    observed=mean(r["safe"] for r in rows)))
    return dict(peers=comparison,calibration=calibration,evaluated=metrics(tests),selected=metrics(selected),
        bands=[dict(side=s,distance=d,**metrics(v)) for (s,d),v in sorted(bands.items())],
        windows=[dict(side=s,window=w,**metrics(v)) for (s,w),v in sorted(times.items())],
        reversals=[dict(vol=vol,n=len(g),rate=mean(r["reversed"] for r in g))
                   for vol in ("normal","high") if (g:=[r for r in directional if r["vol"]==vol])],
        cases=cases[-8:],warmup=WARMUP)
