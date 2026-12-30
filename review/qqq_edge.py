"""Offline only. Run python -m review.qqq_edge ROOT START END on completed dates."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
from math import isfinite
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo
import argparse
import json

import numpy as np
from scipy.optimize import linprog
from scipy.special import xlogy
from app.analytics import qqq_lab
from app.services.exit_study import read
from app.services import flow_pairs
from app.services.managed_study import ARMS
from app.services.session_paper import FILE, STUDY

ET = ZoneInfo("America/New_York")


def finite(value):
    return type(value) in (int, float) and isfinite(value)


def load(root, name, arms, start, end):
    """Only terminal QQQ receipts. Do not expose raw identifiers in output."""
    out = {key: [] for key in arms}
    counts = {key: Counter() for key in arms}
    if not (root/name).is_file():
        return None, None
    with closing(read(root/name)) as db:
        db.execute("PRAGMA query_only=ON")
        for day, arm, style, slot, entered, terms, net, closed, reason in db.execute(
            """SELECT day,symbol,style,slot,entered,terms,net,closed,reason FROM trials
               WHERE day BETWEEN ? AND ? ORDER BY day,closed,slot,style""", (str(start),str(end))):
            if arm not in arms:
                continue
            c = counts[arm]
            if reason == "unresolved" or closed is None or not reason:
                c["unresolved" if reason else "open"] += 1
                continue
            try:
                x = json.loads(terms)
                if not all(finite(v) for v in (entered,closed,net,x["risk"],x["cost"],x["ev"],x["pop"])):
                    raise ValueError
                if (entered > closed or x["risk"] <= 0 or x["cost"] < 0 or not 0 <= x["pop"] <= 1
                    or any(datetime.fromtimestamp(t, ET).date().isoformat()!=day for t in (entered,closed))
                    or len(x["legs"]) not in (1,2)):
                    raise ValueError
                out[arm].append(dict(day=day,style=style,slot=slot,entered=entered,closed=closed,
                    reason=reason,net=round(net,2),risk=x["risk"],ev=x["ev"],cost=x["cost"],
                    legs=len(x["legs"]),x=x))
                c["closed"] += 1
            except (TypeError,KeyError,ValueError,OverflowError,OSError):
                c["invalid"] += 1
    return out, counts


def summary(rows):
    if not rows:
        return {"closed":0}
    y = np.array([r["net"] for r in rows],float)
    risk = sum(r["risk"] for r in rows)
    loss = -y[y<0].sum()
    curve = np.cumsum(np.r_[0,y])
    out = dict(closed=len(y),sessions=len({r["day"] for r in rows}),
        net=round(float(y.sum()),2),expectancy=round(float(y.mean()),2),
        win_rate=float(np.mean(y>0)),profit_factor=float(y[y>0].sum()/loss) if loss else None,
        net_per_100_risk=round(100*float(y.sum())/risk,2),
        worst_decile_mean=float(np.sort(y)[:int(np.ceil(.1*len(y)))].mean()),
        closed_drawdown=round(float((np.maximum.accumulate(curve)-curve).max()),2),
        included_costs=round(sum(r["cost"] for r in rows),2),
        extra_cents_per_leg_each_way={str(c):round(sum(r["net"]-2*c*r["legs"] for r in rows),2)
                                      for c in (0,1,2,5)})
    for key in ("entry_delay","exit_delay","entry_drift","exit_drift"):
        v = [r["x"][key] for r in rows if finite(r["x"].get(key))]
        out[key] = dict(n=len(v),mean=mean(v) if v else None)
    return out


def interval(values):
    """Exploratory circular five-session block bootstrap, one observation per day."""
    n = len(values)
    if n < 20:
        return None
    rng = np.random.default_rng(1251)
    starts = rng.integers(n,size=(2000,(n+4)//5,1))
    idx = ((starts+np.arange(5))%n).reshape(2000,-1)[:,:n]
    return np.quantile(np.asarray(values)[idx].mean(axis=1),[.025,.975]).tolist()


def attribution(root,start,end):
    fixed = flow_pairs.comparison_period(root,start,end,quant=True)
    data = fixed["groups"].get("all")
    if not data:
        return dict(coverage=fixed["coverage"],matched=0)
    result = dict(coverage=fixed["coverage"],matched=data["matched"])
    for arm in ARMS:
        diff = np.array([v for _,v in data[arm]["points"]])-np.array([v for _,v in data["quant"]["points"]])
        daily = np.diff(np.r_[0,diff])
        result[arm] = dict(net_delta_vs_include_all=round(float(diff[-1]),2),
            skips=data[arm]["skips"],daily_delta_interval=interval(daily) if start!=end else None)
    return result


def features(r):
    return [r["ev"]/r["risk"],2*r["x"]["opening_cost"]/r["risk"],r["risk"],r["legs"]]


def forecast(train, row):
    """Managed net-positive endpoint, distinct from expiry POP. Prior dates only."""
    def available(r):
        v = r["x"].get("opening_cost")
        return finite(v) and v >= 0
    if not available(row):
        return None
    past = [r for r in train if r["day"] < row["day"] and available(r)][-500:]
    local = [r for r in past if r["style"]==row["style"]]
    if len(local)<20 or len({r["day"] for r in local})<10:
        return None
    other = [r for r in past if r["style"]!=row["style"]]
    prior = (1+sum(r["net"]>0 for r in other))/(2+len(other))
    net = np.array([r["net"] for r in local])
    prob = float(((net>0).sum()+10*prior)/(10+len(net)))
    X = np.array([features(r) for r in local+[row]])
    tree = qqq_lab.boosted(X,(net>0).astype(float),prob)
    # Conditional lower quartile of return per risk using pinball loss.
    z = np.column_stack([np.ones(len(X)),X[:,:2]])
    n = len(net)
    fit = linprog(np.r_[np.zeros(3),np.full(n,.25),np.full(n,.75)],
        A_eq=np.hstack([z[:-1],np.eye(n),-np.eye(n)]), b_eq=net/X[:-1,2],
        bounds=[(None,None)]*3+[(0,None)]*(2*n),method="highs",options={"time_limit":1})
    lower = float(z[-1]@fit.x[:3]) if fit.success and np.linalg.matrix_rank(z[:-1])==3 else None
    return dict(pooled=prob,boosted=tree,q25_return=lower,
                prior_mean=float(net.mean()),training_count=n)


def walk(rows):
    held = []
    for i,r in enumerate(rows):
        estimate = forecast(rows[:i],r)
        if estimate:
            held.append((r,estimate))
    result = dict(eligible=len(held),unscored=len(rows)-len(held))
    if not held:
        return result
    y = np.array([int(r["net"]>0) for r,_ in held])
    for name in ("pooled","boosted"):
        p = np.clip([est[name] for _,est in held],1e-6,1-1e-6)
        result[name] = dict(brier=float(np.mean((p-y)**2)),
            log_loss=float(-np.mean(xlogy(y,p)+xlogy(1-y,1-p))))
    rated = [(r,e) for r,e in held if e["q25_return"] is not None]
    result["quantile_coverage"] = mean(r["net"]/r["risk"]<=e["q25_return"] for r,e in rated) if rated else None
    # Frozen abstention comparison. No replacements for skipped trades.
    result["comparisons"] = {name:summary([r for r,e in held if rule(r,e)]) for name,rule in {
        "all":lambda r,e:True, "positive_ev":lambda r,e:r["ev"]>0,
        "positive_prior_and_ev":lambda r,e:r["ev"]>0 and e["prior_mean"]>0}.items()}
    return result

def exposure(rows):
    """Conservative additive modeled loss while simultaneous fills overlap."""
    events = [(r[t],sign*r["risk"]) for r in rows for t,sign in (("entered",1),("closed",-1))]
    total = peak = 0
    for _,change in sorted(events,key=lambda e:(e[0],-e[1])):
        total += change
        peak = max(peak,total)
    return round(peak,2)


def exits(rows):
    """Cumulative incidence of the first recorded exit, competing events included."""
    return {str(m):{k:sum(r["reason"]==k and r["closed"]-r["entered"]<=60*m for r in rows)/len(rows)
                    for k in ("protective stop","profit target","session close")} for m in (5,15,30,60)} if rows else {}


def report(root,start,end):
    if end>=datetime.now(ET).date() or start>end or (end-start).days>366:
        raise ValueError("Select completed dates within one year")
    result=dict(start=str(start),end=str(end),scope="QQQ paper only",portfolios={})
    for name,arms in ((FILE,("QQQ",)),(STUDY,ARMS)):
        portfolios,coverage=load(root,name,arms,start,end)
        for arm in arms:
            if portfolios is None:
                result["portfolios"][arm]=None
                continue
            rows=portfolios[arm]
            daily=defaultdict(float)
            styles=defaultdict(list)
            for r in rows:
                daily[r["day"]]+=r["net"]
                styles[r["style"]].append(r)
            result["portfolios"][arm]=dict(coverage=dict(coverage[arm]),overall=summary(rows),
                styles={k:summary(v) for k,v in styles.items()},peak_concurrent_closed_risk=exposure(rows),
                observed_exits=exits(rows),daily_net_interval=interval(list(daily.values())),
                validation=walk(rows))
    result["fixed_horizon_only"]=attribution(root,start,end)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("start",type=date.fromisoformat)
    parser.add_argument("end",type=date.fromisoformat)
    args=parser.parse_args()
    print(json.dumps(report(args.root,args.start,args.end),allow_nan=False,indent=2))
