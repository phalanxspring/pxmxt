"""Daily paired differences and walk-forward monitoring. Never changes orders."""
from collections import Counter,defaultdict,deque
from functools import lru_cache
from itertools import combinations
from math import ceil,sqrt
from statistics import fmean,stdev

from scipy.stats import t


@lru_cache(maxsize=400)
def critical(n):
    return float(t.ppf(1-.05/6,n-1))


def confidence(values):
    n=len(values)
    if n<2:
        return dict(days=n,mean=None,low=None,high=None,needed=None)
    mu=fmean(values)
    sd=stdev(values)
    # Planning estimate for $5/session with 80% power, three two-sided contrasts.
    needed=max(2,ceil(((2.394+.842)*sd/5)**2)) if sd else None
    half=critical(n)*sd/sqrt(n)
    return dict(days=n,mean=round(mu,2),low=round(mu-half,2) if sd else None,
                high=round(mu+half,2) if sd else None,needed=needed)


def weights(history):
    if len(history)<20:
        return (1/3,)*3
    strengths=[]
    for values in zip(*history):
        mean=fmean(values)
        sd=stdev(values)
        strengths.append(1+max(-.5,min(.5,mean/max(5,sd))))
    return tuple(s/sum(strengths) for s in strengths)


def learn(days,arms):
    # Rows are date totals ordered oldest first. No same-day outcomes in weights.
    history=deque(maxlen=60)
    forward=[]
    for row in days:
        if len(history)>=20:
            forward.append(sum(w*v for w,v in zip(weights(history),row))-fmean(row))
        history.append(row)
    intervals=[]
    for i,j in combinations(range(3),2):
        ci=confidence([r[i]-r[j] for r in days])
        intervals.append(dict(left=arms[i],right=arms[j],**ci))
    test=confidence(forward)
    status="collecting"
    if len(days)>=60:
        status="equal weights"
        if test["low"] is not None and test["low"]>0 and sum(forward[-20:])>0:
            status="adaptive shadow"
    selected=weights(history) if status=="adaptive shadow" else (1/3,)*3
    return dict(days=len(days),weights=dict(zip(arms,selected)),proposed=dict(zip(arms,weights(history))),
                intervals=intervals,
                walk=test,status=status)


def performance(events,arm):
    cash=[x["net"][arm] for x in events if arm in x["net"]]
    days=defaultdict(float)
    states=Counter()
    exits=Counter()
    avoided=missed=0
    for x in events:
        state=x["states"][arm]
        states[state]+=1
        if arm in x["exits"]:
            exits[x["exits"][arm]]+=1
        if state in ("closed","skip"):
            days[x["day"]]+=x["net"].get(arm,0)
        if state=="skip" and x["net"] and not x.get("picks"):
            # Same clock, legs and book. Count a shared counterfactual only once.
            other=next(iter(x["net"].values()))
            avoided+=max(-other,0)
            missed+=max(other,0)
    equity=peak=drawdown=0
    points=[]
    for day,value in sorted(days.items()):
        equity+=value
        peak=max(peak,equity)
        drawdown=max(drawdown,peak-equity)
        points.append([day,round(equity,2)])
    sd=stdev(days.values()) if len(days)>1 else 0
    gain=sum(max(0,v) for v in cash)
    loss=-sum(min(0,v) for v in cash)
    return dict(arm=arm,trades=len(cash),net=round(sum(cash),2),
                rate=sum(v>0 for v in cash)/len(cash) if cash else None,
                average=round(fmean(cash),2) if cash else None,
                factor=round(gain/loss,3) if loss else None,drawdown=round(drawdown,2),
                adjusted=round(fmean(days.values())/sd,3) if sd else None,
                rolling=round(sum(list(days.values())[-20:]),2),
                missed=round(missed,2),avoided=round(avoided,2),states=dict(states),
                exits=dict(exits),points=points)


def disagreement(items, arms):
    """Compare only complete ranked choices. Zero for deliberate skips, never missing fills."""
    ranked = [x for x in items if x.get("picks")]
    reviewed = [x for x in ranked if all(x["picks"].get(a) is not None for a in arms)]
    split = [x for x in reviewed if len(set(x["picks"].values())) > 1]
    settled = [x for x in split if x["net"] and all(
        (x["states"][a] == "closed" and a in x["net"]) or
        (x["states"][a] == "skip" and x["picks"][a] == 0) for a in arms)]
    net = {a: round(sum(x["net"].get(a, 0) for x in settled), 2) for a in arms}
    return dict(ranked=len(ranked), reviewed=len(reviewed), split=len(split),
                settled=len(settled), net=net,
                delta={a: round(v-net["control"], 2) for a,v in net.items()})


def summarize(events,arms):
    groups=defaultdict(list)
    for x in events:
        groups["all"].append(x)
        groups[x["style"]].append(x)
    result={}
    for style,items in groups.items():
        totals=defaultdict(lambda:[0.,0.,0.])
        regimes=Counter()
        matched=0
        for x in items:
            regimes[x["regime"]]+=1
            if not x["net"] or any(s not in ("closed","skip") for s in x["states"].values()):
                continue
            matched+=1
            for i,arm in enumerate(arms):
                totals[x["day"]][i]+=x["net"].get(arm,0)
        result[style]=dict(cases=len(items),agreement=disagreement(items,arms),matched=matched,regimes=dict(regimes),
            memory=sum(x["memory"] for x in items),arms=[performance(items,a) for a in arms],
            learning=learn([totals[d] for d in sorted(totals)],arms))
    return result
