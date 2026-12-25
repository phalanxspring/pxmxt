"""QQQ research-only vertical entry checks, independent of order eligibility."""
from collections import defaultdict
from math import ceil, isfinite
from statistics import fmean

from app.services.history_options import COSTS

MIN_DAYS = 20
MIN_CASES = 30
METHODS = ("archive","reward","expectancy","history")


def evaluate(profit,loss,gross_ev,quantity,commission=0.,additional=0.):
    """Natural bid/ask is already in the payoff. Charge each friction once."""
    if (type(quantity) is not int or quantity<=0 or not all(isfinite(x) for x in
            (profit,loss,gross_ev,commission,additional)) or min(profit,loss)<=0 or
            min(commission,additional)<0 or not -loss-.00001<=gross_ev<=profit+.00001):
        raise ValueError("Invalid vertical economics")
    fee = max(commission,2*quantity*COSTS.fee_per_contract_per_side)
    slip = 200*quantity*COSTS.slippage_per_share_per_side
    cost = fee+slip+additional
    gain,risk,ev = (round(x,2) for x in (profit-cost,loss+cost,gross_ev-cost))
    return dict(gain=gain,risk=risk,ev=ev,ratio=gain/risk,edge=ev/risk,
                cost=round(cost,2),fees=round(fee,2),slippage=round(slip,2),
                additional=round(additional,2),round_trip=round(cost+fee+slip,2),
                recovery=ceil(round(risk/gain,9)) if gain>0 else None,
                failure_limit=gain/(gain+risk) if gain>0 else None)


def bucket(strategy,pop,ratio):
    if not 0<=pop<=1:
        raise ValueError("Invalid POP")
    tier=sum(ratio>=cut for cut in (.2,.5,1))
    return f"{strategy}:{min(9,int(10*pop))}:{tier}"


def profile(samples):
    """Equal weight per date. Payout fractions preserve partial gains/losses."""
    by_day=defaultdict(list)
    for day,pnl,gain,risk in samples:
        if gain<=0 or risk<=0 or not -risk-.001<=pnl<=gain+.001:
            raise ValueError("Invalid settlement")
        by_day[day].append((pnl<=0,max(pnl,0)/gain,max(-pnl,0)/risk))
    if not by_day:
        return None
    failure,up,down = [fmean(fmean(x[i] for x in observations)
                             for observations in by_day.values()) for i in range(3)]
    return dict(n=len(samples),days=len(by_day),failure=failure,up=up,down=down,
                avg_win_fraction=up/(1-failure) if failure<1 else 0.,
                avg_loss_fraction=down/failure if failure>0 else 0.,
                ready=len(samples)>=MIN_CASES and len(by_day)>=MIN_DAYS)


def assess(terms,floor,limit,stats=None):
    if not isfinite(floor) or not .01<=floor<=10 or not isfinite(limit) or limit<=0:
        raise ValueError("Invalid entry policy")
    empirical=None
    if stats and stats["ready"]:
        failed=stats["failure"]
        empirical=round((1-failed)*terms["gain"]*stats["avg_win_fraction"]
                        -failed*terms["risk"]*stats["avg_loss_fraction"],2)
    reason=None
    if terms["risk"]>limit:
        reason="Loss cap exceeded after costs"
    elif terms["ratio"]<floor:
        reason="Reward below minimum after costs"
    elif terms["ev"]<=0:
        reason="No positive expectancy after costs"
    elif empirical is not None and empirical<=0:
        reason="Prior outcomes do not cover risk"
    return dict(**terms,history=stats,empirical=empirical,reason=reason)


def compare(sessions):
    """Settle each day's observations only after selecting all of its entries."""
    prior=defaultdict(list)
    results={key:[] for key in METHODS}
    eligible=qualified=0
    for day,slots in sorted(sessions.items()):
        seen=set()
        profiles={key:profile(values) for key,values in prior.items()}
        for rows in slots:
            if not rows:
                continue
            ordered=sorted(rows,key=lambda row:row["rank"])
            reward=[]
            positive=[]
            screened=[]
            for r in ordered:
                t=r["terms"]
                check=assess(t,.2,500,profiles.get(r["bucket"]))
                eligible+=1
                qualified+=int(check["empirical"] is not None)
                if t["risk"]<=500 and t["ratio"]>=.2:
                    reward.append(r)
                    if t["ev"]>0:
                        positive.append(r)
                        if check["reason"] is None:
                            screened.append(r)
            def best(pool):
                return max(pool,key=lambda r:r["terms"]["edge"],default=None)
            picks=(ordered[0],next(iter(reward),None),best(positive),best(screened))
            for key,pick in zip(METHODS,picks,strict=True):
                results[key].append(pick["pnl"] if pick else None)
            for r in ordered:
                if tuple(r["id"]) in seen:
                    continue
                seen.add(tuple(r["id"]))
                t=r["terms"]
                prior[r["bucket"]].append((day,r["pnl"],t["gain"],t["risk"]))
    summary={}
    for key,items in results.items():
        traded=[x for x in items if x is not None]
        summary[key]=dict(trades=len(traded),skips=len(items)-len(traded),
            failed=sum(x<=0 for x in traded),mean=round(fmean(traded),2) if traded else None,
            per_slot=round(sum(traded)/len(items),2) if items else None,
            worst=min(traded,default=None))
    return (dict(methods=summary,candidates=eligible,qualified=qualified,
                 slots=len(results["archive"]),days=sum(bool(v) for v in sessions.values())),
            {k:profile(v) for k,v in prior.items()})


def daily_validation(sessions):
    """Single spread per observed day. Only inspect settlement after each selection."""
    import numpy as np
    policies = ("archive", "expectancy", "cost_stress")
    results = {name: [] for name in policies}
    for day, slots in sorted(sessions.items()):
        if not any(slots):
            continue
        choices = {}
        for rows in slots:
            if not rows:
                continue
            choices.setdefault("archive", min(rows,key=lambda r:r["rank"]))
            for name, multiplier in (("expectancy",0),("cost_stress",1)):
                if name in choices:
                    continue
                eligible = []
                for row in rows:
                    t = row["terms"]
                    extra = multiplier*t["slippage"]
                    risk = t["risk"]+extra
                    if (risk<=500 and t["gain"]-extra>=.2*risk and t["ev"]>extra):
                        eligible.append(((t["ev"]-extra)/risk,-row["rank"],row))
                if eligible:
                    choices[name] = max(eligible,key=lambda item:item[:2])[2]
        for name in policies:
            r = choices.get(name)
            results[name].append((r["pnl"],r["terms"]["slippage"]) if r else None)
    days = len(results["archive"])
    if not days:
        return None
    # Resample paired consecutive blocks to preserve short-term dependence.
    blocks = None
    if days>=30:
        starts = np.random.default_rng(361).integers(days,size=(2000,ceil(days/5)))
        blocks = ((starts[:,:,None]+np.arange(5))%days).reshape(2000,-1)[:,:days]
    baseline = np.array([x[0] for x in results["archive"]])
    summary = {}
    for name, items in results.items():
        pnl = np.array([x[0] if x else 0. for x in items])
        stress = np.array([x[0]-x[1] if x else 0. for x in items])
        curve = np.r_[0.,pnl.cumsum()]
        diff = pnl-baseline
        count = sum(x is not None for x in items)
        band = None
        if blocks is not None and count>=20 and name!="archive":
            band = np.quantile(diff[blocks].mean(axis=1),[.025,.975]).tolist()
        summary[name] = dict(trades=count, wins=int((pnl>0).sum()), net=round(float(pnl.sum()),2),
            stressed=round(float(stress.sum()),2), drawdown=round(float((np.maximum.accumulate(curve)-curve).max()),2),
            delta=round(float(diff.mean()),2), interval=band)
    return dict(days=days,policies=summary)
