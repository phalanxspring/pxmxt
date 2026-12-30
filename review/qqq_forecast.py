"""QQQ retrospective forecast validation and saved-decision scoring only."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sys

import numpy as np

from review import qqq_edge as edge
from review.qqq_audit import grid
from review.qqq_delay import receipt
from review.qqq_gates import gates
from review.qqq_scenarios import contract

HORIZON = 6
MIN_PRIOR = 60
NEIGHBORS = 20


def features(bars):
    closes = bars[:,4]
    returns = np.diff(np.log(np.r_[bars[0,1],closes]))
    return np.array([np.log(closes[-1]/bars[0,1]),returns[-3:].sum(),
                     np.log(bars[:,2].max()/bars[:,3].min()),
                     np.linalg.norm(returns[-6:])])


def target(bars,n):
    window = bars[n:n+HORIZON]
    last = bars[n-1,4]
    changes = np.diff(np.log(np.r_[last,window[:,4]]))
    return np.array([window[:,3].min()/last,window[:,2].max()/last,
                     np.linalg.norm(changes)*10000])


def predict(x,X,Y):
    """X and Y contain only earlier dates at the identical session offset."""
    if len(X)<MIN_PRIOR:
        return None
    distances = np.linalg.norm((X-x)/X.std(axis=0).clip(min=1e-8),axis=1)
    paths = Y[np.argsort(distances,kind="stable")[:NEIGHBORS]]
    result = dict(direction=float(x[0]),vol=float(np.median(paths[:,2])), baseline_vol=float(np.median(Y[:,2])),
                  persistence=float(x[3]*10000), moves=paths[:,:2], reversal=None)
    if abs(x[0])>=.001:
        side = 0 if x[0]>0 else 1
        def frequency(p):
            return float(np.mean(p[:,side]<=np.exp(-x[0]) if side==0 else p[:,side]>=np.exp(-x[0])))
        base = frequency(Y)
        result.update(reversal=(NEIGHBORS*frequency(paths)+10*base)/(NEIGHBORS+10),
                      baseline_reversal=base)
    return result


def walk(history):
    """Generate before inserting a date's realized outcomes into its training set."""
    predictions = {}
    for length in sorted({len(b) for b in history.values()}):
        days = sorted(d for d,b in history.items() if len(b)==length)
        for n in range(6,length-HORIZON+1):
            X = np.empty((len(days),4))
            Y = np.empty((len(days),3))
            for i,d in enumerate(days):
                b = history[d]
                X[i] = features(b[:n])
                forecast = predict(X[i],X[max(0,i-120):i],Y[max(0,i-120):i])
                Y[i] = target(b,n)
                if forecast is None:
                    continue
                observed = b[n:n+HORIZON]
                touch = (observed[:,3].min()<=b[0,1] if X[i,0]>0
                         else observed[:,2].max()>=b[0,1])
                predictions[d,int(b[n,0]//300)] = (forecast,float(Y[i,2]),int(touch))
    return predictions


def validate(predictions):
    losses = defaultdict(lambda:defaultdict(list))
    bins = defaultdict(list)
    for (day,_),(p,vol,hit) in predictions.items():
        for name in ("vol","baseline_vol","persistence"):
            losses["volatility"][day].append(abs(p[name]-vol))
        if p["reversal"] is not None:
            for name in ("reversal","baseline_reversal"):
                losses["reversal"][day].append((p[name]-hit)**2)
            bins[min(4,int(p["reversal"]*5))].append((p["reversal"],hit))
    result = {}
    for metric,daily in losses.items():
        width = 3 if metric=="volatility" else 2
        days = [np.asarray(daily[d]).reshape(-1,width) for d in sorted(daily)]
        daily_means = np.stack([a.mean(axis=0) for a in days])
        scores = daily_means.mean(axis=0)
        result[metric] = dict(sessions=len(days),windows=sum(map(len,days)),
            model=float(scores[0]),baseline=float(scores[1]),
            improvement_interval=edge.interval((daily_means[:,1]-daily_means[:,0]).tolist()))
        if width==3:
            result[metric]["persistence"] = float(scores[2])
    result["calibration"] = {str(k):dict(n=len(v),forecast=float(np.mean(v,axis=0)[0]),
                                          observed=float(np.mean(v,axis=0)[1]))
                             for k,v in sorted(bins.items())}
    return result


def score(r, forecast, friction):
    """Uncalibrated ranking index for one sold vertical. No win probability."""
    if r["style"] not in ("bear_call","bull_put"):
        return None
    c = contract(r)
    short, = [leg for leg in c["legs"] if leg["units"]<0]
    bearish = r["style"]=="bear_call"
    if len(c["legs"])!=2 or any(leg["kind"]!=("call" if bearish else "put") for leg in c["legs"]):
        raise ValueError
    spot = c["spot"]
    strike = short["strike"]
    stress = friction + 2*r["legs"]
    budget = r["x"]["target"]
    distance = (strike/spot-1 if bearish else 1-strike/spot)
    if distance<=0:
        return dict(cost=-1,volatility=-1,combined=-1)
    side = forecast["moves"][:,1 if bearish else 0]*spot
    touched = float(np.mean(side>=strike if bearish else side<=strike))
    # Buffer is unitless. A reversal matters only when it points toward the short strike.
    adverse = (forecast["direction"]<0 if bearish else forecast["direction"]>0)
    risk = max(touched,(forecast["reversal"] or 0) if adverse else 0)
    scale = min(1, distance*10000/max(1e-8,forecast["vol"]))
    cost = 1-stress/budget
    return dict(cost=cost,volatility=cost-(1-scale),combined=cost-(1-scale*(1-risk)))


def select(scored, key):
    slots = defaultdict(list)
    for r in scored:
        slots[r["slot"]].append(r)
    picks = []
    for group in slots.values():
        top = min(group,key=lambda r:(-r[key],r["style"]))
        if top[key]>0:
            picks.append(top)
    return picks


def metrics(rows):
    return dict(n=len(rows),net=round(sum(r["net"] for r in rows),2) if rows else None,
                stressed=round(sum(r["net"]-2*r["legs"] for r in rows),2) if rows else None,
                wins=sum(r["net"]>0 for r in rows))


def paired_ranks(scored):
    """No rejection threshold here. Compare identical multi-candidate slots only."""
    groups = defaultdict(list)
    for r in scored:
        groups[r["slot"]].append(r)
    contests = [v for v in groups.values() if len(v)>1]
    picks = {key:[min(group,key=lambda r:(-r[key],r["style"])) for group in contests]
             for key in ("cost","volatility","combined")}
    return {key:dict(**metrics(v),changed=sum(a["style"]!=b["style"]
                for a,b in zip(v,picks["cost"]))) for key,v in picks.items()}


def rescore(rows,signals,predictions):
    counts = Counter()
    scored = []
    for r in rows:
        if r["style"] not in ("bear_call","bull_put"):
            counts["other_style"] += 1
            continue
        hit = predictions.get((r["day"],r["slot"]))
        if hit is None:
            counts["outside_forecast"] += 1
            continue
        try:
            t,raw = signals[r["day"],r["style"],r["slot"]]
            signal = json.loads(raw)
            receipt(r,t,signal)
            _,friction = gates(r,t,signal)
            values = score(r,hit[0],friction)
        except (ValueError,TypeError,KeyError,OverflowError):
            counts["invalid"] += 1
            continue
        scored.append(dict(slot=r["slot"],style=r["style"],net=r["net"],legs=r["legs"],**values))
    slots = Counter(r["slot"] for r in scored)
    return dict(excluded=counts, slots=len(slots), competitive_slots=sum(n>1 for n in slots.values()),
                matched_ranks=paired_ranks(scored),eligible=metrics(scored),
                volatility=metrics(select(scored,"volatility")),cost=metrics(select(scored,"cost")),
                combined=metrics(select(scored,"combined")))


def study(root,start,end):
    if not start<=end<datetime.now(edge.ET).date() or end>date(2026,12,29):
        raise ValueError("Outside authorized period")
    history = {}
    rejected = 0
    with closing(edge.read(root/"historical-qqq-v1.sqlite")) as db:
        for day,raw in db.execute("SELECT day,bars FROM sessions WHERE symbol='QQQ' AND day BETWEEN ? AND ?",
                                  (str(end-timedelta(days=274)),str(end))):
            try:
                history[day] = grid(day,json.loads(raw))
            except (ValueError,TypeError):
                rejected += 1
    predictions = walk(history)
    out = dict(grids=len(history),rejected=rejected,validation=validate(predictions),arms={})
    for file,arms in ((edge.FILE,("QQQ",)),(edge.STUDY,edge.ARMS)):
        groups,coverage = edge.load(root,file,arms,start,end)
        with closing(edge.read(root/file)) as db:
            for arm in arms:
                signals = {(d,s,t):(at,x) for d,s,t,at,x in db.execute(
                    "SELECT day,style,slot,decided,terms FROM signals "
                    "WHERE symbol=? AND day BETWEEN ? AND ? AND state='entered'",
                    (arm,str(start),str(end)))}
                out["arms"][arm] = dict(coverage=coverage[arm],**rescore(groups[arm],signals,predictions))
    return out


if __name__=="__main__":
    print(json.dumps(study(Path(sys.argv[1]),date.fromisoformat(sys.argv[2]),
                           date.fromisoformat(sys.argv[3])),indent=2,allow_nan=False))
