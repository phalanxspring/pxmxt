"""QQQ put vertical diagnostics. Never import execution or discretionary receipts."""
import json
import math
from statistics import NormalDist

import numpy as np

from app.analytics.session_paper import impact


def paths(bars, start, end, slot, spot):
    """Same-clock historical continuations, scaled to the current index level."""
    n = (slot-start)//300
    length = (end-start)//300
    if n<1 or n>=length:
        return None
    prior = [b for b in bars if len(b)==length and b[-1,0]<start]
    if len(prior)<40:
        return None
    a = np.array(prior)
    scale = spot/a[:,n,1]
    return np.min(a[:,n:,3],axis=1)*scale, a[:,-1,4]*scale


def distribution(sample, short, long, credit, quantity):
    low, terminal = sample
    pnl = credit-100*quantity*np.clip(short-terminal,0,short-long)
    touched = low<=short
    tail = np.sort(pnl)[:math.ceil(len(pnl)*.05)]
    return dict(days=len(pnl),touch=float(touched.mean()),win=float((pnl>0).mean()),
                touched=int(touched.sum()),
                finish_positive_after_touch=float((pnl[touched]>0).mean()) if touched.any() else None,
                mean_net=round(float(pnl.mean()),2),worst_five_pct=round(float(tail.mean()),2))


def economics(sell, buy, spot, seconds, quantity):
    if (not 0<buy.strike<sell.strike<spot or seconds<=0 or
            not 1<=quantity<=min(sell.size,buy.size) or abs(sell.at-buy.at)>2):
        return None
    gross = round((sell.bid-buy.ask)*100*quantity,2)
    width = (sell.strike-buy.strike)*100*quantity
    costs = round(quantity*sum(1.30+2*impact(q.bid,q.ask,q.size) for q in (sell,buy)),2)
    if not costs<gross<width:
        return None
    gain = round(gross-costs,2)
    sigma = (sell.iv+buy.iv)/2*math.sqrt(seconds/(365*86400))
    breakeven = sell.strike-gain/(100*quantity)
    if not 0<sigma<math.inf or breakeven<=0:
        return None
    pop = NormalDist().cdf(math.log(spot/breakeven)/sigma-sigma/2)
    return dict(short=sell.strike,long=buy.strike,quantity=quantity,gross=gross,
                costs=costs,gain=gain,risk=round(width-gain,2),pop=pop,breakeven=breakeven)


def mark(idea, sell, buy, now, freshness=15):
    """Conservative two-leg close estimate with minimum displayed size."""
    if (sell.strike!=idea["short"] or buy.strike!=idea["long"] or
            abs(sell.at-buy.at)>min(2,freshness) or
            any(not 0<=now-q.at<=freshness or q.at<=idea["at"]
                or q.size<idea["quantity"] or not 0<q.bid<=q.ask<math.inf
                for q in (sell,buy))):
        return None
    debit = sell.ask-buy.bid
    if debit<0:
        return None
    exit_cost = sum(.65+impact(q.bid,q.ask,q.size) for q in (sell,buy))
    return round(idea["gross"]-idea["costs"]/2-idea["quantity"]*(100*debit+exit_cost),2)


def trajectory(idea, points, cutoff):
    """Observed excursions only. A later mark cannot fill an earlier trigger."""
    ordered = sorted((t,net) for t,net in points if idea["at"]<t<=cutoff and math.isfinite(net))
    adverse = recovery = trigger = exit_net = reason = None
    for t, net in ordered:
        if adverse is None and net<0:
            adverse=t
        if adverse is not None and recovery is None and net>=0 and t>adverse:
            recovery=t
        if trigger is None:
            if net<=-.25*idea["risk"]:
                reason="loss"
            elif net>=.30*idea["gain"]:
                reason="profit"
            if reason:
                trigger=t
        elif exit_net is None and 1<=t-trigger<=5:
            exit_net=net
    return dict(samples=len(ordered),low=min((v for _,v in ordered),default=None),
                high=max((v for _,v in ordered),default=None),
                underwater=adverse is not None if ordered else None,
                recovery_seconds=None if recovery is None else round(recovery-adverse,2),
                trigger=trigger,reason=reason,next_mark=exit_net,
                longest_gap=max((b[0]-a[0] for a,b in zip(ordered,ordered[1:])),default=None))


def select(puts, spot, at, end, sample):
    """Bound search to the nearest 24 eligible OTM strikes and ten units."""
    if sample is None:
        return None,"short_history"
    menu = sorted((q for q in puts.values() if q.strike<spot),
                  key=lambda q:-q.strike)[:24]
    if len(menu)<2:
        return None,"thin_chain"
    floor = float(np.quantile(sample[1],.10))
    choices = []
    near = []
    for i,sell in enumerate(menu):
        if sell.strike>floor:
            continue
        for buy in menu[i+1:]:
            unit = economics(sell,buy,spot,end-at,1)
            if not unit or unit["pop"]<.85:
                continue
            size = min(10,int(sell.size),int(buy.size),int(400000//round(100*unit["risk"])),
                       60000//round(100*unit["gross"]))
            x = economics(sell,buy,spot,end-at,size)
            if not x or x["risk"]>4000 or x["gross"]>600:
                continue
            stats=distribution(sample,sell.strike,buy.strike,x["gain"],x["quantity"])
            x.update(sell=sell.name,buy=buy.name,at=at,history=stats,
                     score=round(stats["mean_net"]+.05*stats["worst_five_pct"],2))
            near.append(x)
            if x["score"]>0 and stats["win"]>=.85:
                choices.append(x)
    if not choices and near:
        return max(near,key=lambda x:x["score"]),"rejected_observation"
    if not choices:
        return None,"no_positive_tail_adjusted_candidate"
    return max(choices,key=lambda x:(x["score"],x["gross"],-x["risk"])),"selected"


def scan(path, session, slot):
    from app.analytics.session_paper import Contract
    if path.stat().st_size>262144:
        raise ValueError
    d=json.loads(path.read_bytes())
    spot,at=d["spot"],d["at"]
    if (d["symbol"]!="QQQ" or d["slot"]!=slot//300 or not slot<=at<slot+300
            or not 0<=at-d["spot_at"]<=15 or not 0<spot<math.inf):
        raise ValueError
    puts={}
    for raw in d["contracts"]:
        q=Contract(**raw)
        if q.right=="put" and q.eligible("QQQ",session.session_date,at):
            if q.name in puts or not math.isfinite(q.size):
                raise ValueError
            puts[q.name]=q
    return at,spot,puts


def second_mark(idea, second, raw):
    from app.analytics.session_paper import Contract
    at,body,missing=raw
    if not second<=at<second+1:
        return None
    books=json.loads(body)
    absent=json.loads(missing)
    legs=[]
    for name,strike in ((idea["sell"],idea["short"]),(idea["buy"],idea["long"])):
        if name in absent or name not in books:
            return None
        stamp,bid,ask,bs,az=books[name]
        if not all(math.isfinite(v) for v in (stamp,bid,ask,bs,az)):
            return None
        legs.append(Contract(name,strike,"put",bid,ask,0,stamp,min(bs,az)))
    if abs(legs[0].at-legs[1].at)>.25:
        return None
    value=mark(idea,*legs,at,freshness=1)
    return None if value is None else (at,value,min(q.at for q in legs))


def follow(idea, scans, seconds, cutoff):
    points=[]
    assessments=[]
    for at,spot,puts,sample in scans:
        if at<=idea["at"] or at>cutoff:
            continue
        a,b=puts.get(idea["sell"]),puts.get(idea["buy"])
        if a and b:
            net=mark(idea,a,b,at)
            if net is not None:
                points.append((at,net))
                if net<0 and sample is not None:
                    stats=distribution(sample,idea["short"],idea["long"],idea["gain"],idea["quantity"])
                    assessments.append(dict(at=at,mark=net,finish_positive=stats["win"],
                        hold_edge=round(stats["mean_net"]-net,2),
                        exit_signal=net<=-.25*idea["risk"] or stats["mean_net"]<=net))
    deep=trajectory(idea,points,cutoff)
    deep["next_mark"]=None
    high=[p for p in seconds if idea["at"]<p[0]<=cutoff]
    fast=trajectory(idea,[(t,n) for t,n,_ in high],cutoff)
    for rule,trigger in (("fixed",fast["trigger"]),
                         ("adaptive",next((a["at"] for a in assessments if a["exit_signal"]),None))):
        if rule=="adaptive" and fast["trigger"] is not None:
            trigger=min(trigger,fast["trigger"]) if trigger else fast["trigger"]
        fast[rule]=dict(at=trigger,net=next((net for t,net,oldest in high if trigger is not None
                           and 1<=t-trigger<=5 and oldest>trigger),None))
    fast.pop("next_mark")
    for policy in ("fixed","adaptive"):
        if fast[policy]["at"] is None:
            fast[policy]["state"]="no_trigger"
        else:
            fast[policy]["state"]="unpriced" if fast[policy]["net"] is None else "observed"
    return dict(chain_marks=deep,second_marks=fast,underwater_checks=assessments)


def study(engine, session, now):
    from collections import Counter
    from review.shadow_engine import history
    from app.services.scan_evidence import FOLDER
    start,end=int(session.market_open.timestamp()),int(session.market_close.timestamp())
    prior=history(engine.root,session.session_date)
    scans=[]
    ideas=[]
    counts=Counter()
    until=min(end,now)
    for slot in range(start,int(until),300):
        path=engine.root/FOLDER/f"{slot//300}-QQQ.json"
        if not path.is_file() or path.stat().st_mtime>now:
            counts["missing"]+=1
            continue
        try:
            at,spot,puts=scan(path,session,slot)
            if at>until:
                raise ValueError
            sample=paths(prior,start,end,slot,spot)
            scans.append((at,spot,puts,sample))
            if at<end-1200:
                idea,state=select(puts,spot,at,end,sample)
                counts[state]+=1
                if idea:
                    idea["state"]=state
                    ideas.append(idea)
        except (ValueError,KeyError,TypeError,ArithmeticError,OSError):
            counts["invalid"]+=1
    # Each scan is a separate hypothetical path, never a portfolio of simultaneous bets.
    quotes={}
    for idea in ideas:
        key=idea["sell"],idea["buy"],idea["at"]
        quotes.setdefault(key,[])
    for second in sorted(engine.data) if ideas else ():
        if not start<=second<until or not quotes:
            continue
        raw=engine.data[second]
        try:
            names=json.loads(raw[1])
            seen=set()
            for idea in ideas:
                key=idea["sell"],idea["buy"],idea["at"]
                if key in seen or key[0] not in names or key[1] not in names or second<=idea["at"]:
                    continue
                seen.add(key)
                point=second_mark(idea,second,raw)
                if point:
                    quotes[key].append(point)
        except (ValueError,KeyError,TypeError,ArithmeticError):
            counts["bad_second"]+=1
    for idea in ideas:
        key=idea["sell"],idea["buy"],idea["at"]
        idea.update(follow(idea,scans,[p for p in quotes[key] if p[2]>idea["at"]],until))
    paired=[x["second_marks"] for x in ideas if x["state"]=="selected"
            and all(x["second_marks"][k]["net"] is not None for k in ("fixed","adaptive"))]
    return dict(version=1,mode="shadow",promotion=False,
                mean_exit_difference=round(sum(x["adaptive"]["net"]-x["fixed"]["net"]
                    for x in paired)/len(paired),2) if paired else None,day=str(session.session_date),at=now,
                closed=now>=end,scans=len(scans),coverage=dict(counts),paths=ideas,
                with_seconds=sum(bool(x["second_marks"]["samples"]) for x in ideas),
                paired=len(paired))
