"""Offline matched QQQ context study. All timestamps are completed-bar boundaries."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sys

import numpy as np
from app.market_calendar import get_market_session, MarketCalendar
from app.services.futures_history import pair_for
from review import qqq_edge as edge, qqq_forecast as model
from review.qqq_audit import grid


def breadth(bars, basket, minimum=100):
    """No missing bar is forward filled. Only observations through index i count."""
    out = {}
    if len(basket)<minimum:
        return out
    prices = np.asarray(basket)
    for i in range(5,len(bars)-model.HORIZON):
        for_period = prices[:,i-3:i+1]
        valid = for_period[np.isfinite(for_period).all(axis=1) & (for_period>0).all(axis=1)]
        if len(valid)>=minimum:
            returns = np.log(valid[:,-1]/valid[:,0])
            out[i+1] = [float(np.mean(returns>0)),float(np.median(returns)),float(np.std(returns))]
    return out


def future_features(pair, t):
    # Archives use end times. Require a contiguous 15-minute move in both contracts.
    values = []
    for series in pair:
        period = [series.get(t-300*k) for k in (3,2,1,0)]
        if any(not v or not all(edge.finite(z) and z>0 for z in v) for v in period):
            return None
        values.append(float(np.log(period[-1][0]/period[0][0])))
    return values if len(values)==2 else None


def contexts(root,history):
    basket = defaultdict(dict)
    futures = {}
    sources = Counter()
    with closing(edge.read(root/"economic-shadow-v1.sqlite")) as db:
        for day,raw in db.execute("SELECT day,bars FROM sessions WHERE day BETWEEN ? AND ? AND symbol!='QQQ'",
                                  (min(history),max(history))):
            if day not in history:
                continue
            b = history[day]
            line = np.full(len(b),np.nan)
            used = set()
            for bar in json.loads(raw):
                t = bar[0]
                if not edge.finite(t) or (t-b[0,0])%300:
                    continue
                i = int((t-b[0,0])/300)
                if 0<=i<len(line):
                    if i not in used and edge.finite(bar[4]) and bar[4]>0:
                        line[i] = bar[4]
                    else:
                        line[i] = np.nan
                    used.add(i)
            basket[day][len(basket[day])] = line
    wide = {day:breadth(b,list(basket[day].values())) for day,b in history.items()}
    with closing(edge.read(root/"futures-history-v1.sqlite")) as db:
        for day,b in sorted(history.items()):
            d = date.fromisoformat(day)
            prior = None
            for i in range(1,12):
                prior = get_market_session(MarketCalendar.NYSE,d-timedelta(days=i))
                if prior:
                    break
            match = pair_for(db,get_market_session(MarketCalendar.NYSE,d),prior)
            if not match:
                continue
            sources[match[0]] += 1
            futures[day] = {}
            for n in range(6,len(b)-model.HORIZON+1):
                v = future_features(match[2],int(b[n,0]))
                if v is not None:
                    futures[day][n] = v
    return wide,futures,dict(sources)


def matched(history,extra):
    base,aug = {},{}
    for length in sorted({len(b) for b in history.values()}):
        days = sorted(d for d,b in history.items() if len(b)==length)
        for n in range(6,length-model.HORIZON+1):
            eligible = [d for d in days if n in extra.get(d,{})]
            if len(eligible)<=model.MIN_PRIOR:
                continue
            X = np.array([list(model.features(history[d][:n]))+extra[d][n] for d in eligible])
            Y = np.asarray([model.target(history[d],n) for d in eligible])
            for i,d in enumerate(eligible):
                if i<model.MIN_PRIOR:
                    continue
                b = history[d]
                key = (d,int(b[n,0]//300))
                sample = b[n:n+model.HORIZON]
                touch = sample[:,3].min()<=b[0,1] if X[i,0]>0 else sample[:,2].max()>=b[0,1]
                start = max(0,i-120)
                for width,dest in ((4,base),(X.shape[1],aug)):
                    p = model.predict(X[i,:width],X[start:i,:width],Y[start:i])
                    dest[key] = (p,float(Y[i,2]),int(touch))
    return base,aug


def compare(history,extra):
    base,aug = matched(history,extra)
    daily = defaultdict(lambda:defaultdict(list))
    for key,(p,vol,touch) in base.items():
        q = aug[key][0]
        daily["volatility"][key[0]].append([abs(x["vol"]-vol) for x in (p,q)])
        if p["reversal"] is not None:
            daily["reversal"][key[0]].append([(x["reversal"]-touch)**2 for x in (p,q)])
    out = dict(context_dates=sum(bool(v) for v in extra.values()), metrics={})
    for metric,days in daily.items():
        errors = np.array([np.mean(days[d],axis=0) for d in sorted(days)])
        delta = errors[:,0]-errors[:,1]
        out["metrics"][metric] = dict(dates=len(days),windows=sum(map(len,days.values())),
            qqq=float(errors[:,0].mean()),augmented=float(errors[:,1].mean()),
            improvement=float(delta.mean()),interval=edge.interval(delta.tolist()))
    return out


def study(root,end):
    if end>=datetime.now(edge.ET).date() or end>date(2026,12,29):
        raise ValueError("Outside completed history")
    with closing(edge.read(root/"historical-qqq-v1.sqlite")) as db:
        history = {d:grid(d,json.loads(raw)) for d,raw in db.execute(
            "SELECT day,bars FROM sessions WHERE symbol='QQQ' AND day BETWEEN ? AND ?",
            (str(end-timedelta(days=274)),str(end)))}
    wide,futures,sources = contexts(root,history)
    both = {d:{n:v+futures[d][n] for n,v in w.items() if n in futures.get(d,{})}
            for d,w in wide.items()}
    return dict(end=str(end),sessions=len(history),sources=sources,
                breadth=compare(history,wide),futures=compare(history,futures),both=compare(history,both))


if __name__=="__main__":
    print(json.dumps(study(Path(sys.argv[1]),date.fromisoformat(sys.argv[2])),indent=2,allow_nan=False))
