"""Retrospective QQQ experiments only. Every bar key denotes its END in UTC."""
from statistics import correlation, StatisticsError
from math import isfinite

from app.analytics.replay import Forecast, replay
from app.services.history_options import COSTS

ARMS = ("baseline","momentum","activity","qwen","combined")
SIGN = {"long_call":1,"long_put":-1,"short_put":1,"bull_call":1,"bull_put":1,
        "bear_call":-1,"bear_put":-1}


def signal(bars, end):
    """Require four consecutive completed bars of one dated contract."""
    if any(end-i*300 not in bars for i in range(4)):
        return None
    first,second,previous,last = (bars[end-i*300] for i in reversed(range(4)))
    if min(previous[1],last[1])<=0:
        return None
    move = 100*(last[0]/previous[0]-1)
    return dict(move=round(move,5),acceleration_pp=round(move-100*(previous[0]/second[0]-1),5),
                trend=round(100*(last[0]/first[0]-1),5),
                pace=round(last[1]/previous[1],4), contracts_per_min=last[1]/5)


def evidence(pair, at):
    end = int(at.timestamp())//300*300
    a,b = (signal(bars,end) for bars in pair)
    if not a or not b:
        return None
    return dict(nq=a,es=b,relative=round(a["move"]-b["move"],5))


def candidates(rows):
    result = []
    if len({r["rank"] for r in rows})!=len(rows) or any(type(r["rank"]) is not int or
            not 1<=r["rank"]<=25 for r in rows):
        raise ValueError("Ambiguous rank")
    for row in rows:
        if (row["strategy"] not in SIGN or not 0<row["maximum_loss"]<=500
                or not .6<=row["net_pop"]<=1 or not isfinite(row["expected_net_pnl"])):
            continue
        result.append({k:row[k] for k in ("rank","strategy","net_pop","maximum_loss","expected_net_pnl")})
    return sorted(result,key=lambda x:x["rank"])


def agree(r, context):
    side = SIGN[r["strategy"]]
    return all(side*context[k]["move"]>0 for k in ("nq","es"))


def strong(r, context):
    return (agree(r,context) and context["nq"]["pace"]>=1 and
            SIGN[r["strategy"]]*context["nq"]["trend"]>0)


def select(rows,context,choice=None):
    # Stable partition preserves the frozen ranking within each evidence class.
    picks = dict(baseline=rows[0]["rank"])
    for name,rule in (("momentum",agree),("activity",strong)):
        picks[name] = next((r["rank"] for r in rows if rule(r,context)),picks["baseline"])
    if choice is not None:
        r = next((r for r in rows if r["rank"]==choice),None)
        if choice and not r:
            raise ValueError("Invalid model selection")
        picks["qwen"] = choice
        picks["combined"] = choice if r and strong(r,context) and r["expected_net_pnl"]>0 else 0
    return picks


def outcomes(first,last,rows):
    at,chain,original = first
    exit_at,closing,_ = last
    allowed = {r["rank"] for r in rows}
    out = {}
    for r in original:
        if r["rank"] not in allowed:
            continue
        legs = {x["side"]:x["id"] for x in r["legs"]}
        if len(legs)!=len(r["legs"]) or not legs.keys()<={1,-1}:
            raise ValueError("Ambiguous legs")
        trade = Forecast(strategy=r["strategy"],long_symbol=legs.get(1),short_symbol=legs.get(-1),
                         quantity=1,entry=at,exit=exit_at,pop=r["net_pop"],
                         expected_net_pnl=r["expected_net_pnl"],regime="futures replay")
        res = replay(trade,chain,closing,COSTS)
        out[str(r["rank"])] = None if res.pnl is None else round(res.pnl,2)
    return out


def summary(events):
    matched = []
    skipped = 0
    changed = 0
    for base,pick,values in events:
        original = values.get(str(base))
        selected = values.get(str(pick)) if pick else 0
        if original is None or selected is None:
            skipped+=1
            continue
        changed+=int(base!=pick)
        matched.append((original,selected,pick))
    pnl = peak = drawdown = 0
    for _,value,_ in matched:
        pnl+=value
        peak=max(peak,pnl)
        drawdown=max(drawdown,peak-pnl)
    trades = [v for _,v,p in matched if p]
    wins = sum(v for v in trades if v>0)
    losses = [v for v in trades if v<0]
    return dict(n=len(matched),missing=skipped,trades=len(trades),changed=changed,
                net=round(pnl,2) if matched else None,
                delta=round(sum(v-b for b,v,_ in matched),2) if matched else None,
                drawdown=round(drawdown,2) if matched else None,
                win=round(sum(v>0 for v in trades)/len(trades),4) if trades else None,
                loss=round(sum(losses)/len(losses),2) if losses else None,
                factor=round(wins/-sum(losses),3) if losses else None,
                avoided=sum(b<0 and v>=0 for b,v,_ in matched))


def lead_lag(qqq,pair):
    """Compare completed 5m returns with QQQ before, during and after, same session."""
    def change(b,t):
        return b[t][0]/b[t-300][0]-1
    out=[]
    for t in sorted(qqq):
        if (all(t+i in qqq for i in (-600,-300,0,300)) and
                all(t in x and t-300 in x for x in pair)):
            out.append([change(x,t) for x in pair]+[change(qqq,t+i) for i in (-300,0,300)])
    return out


def correlations(values):
    def corr(i,j):
        try:
            return round(correlation([r[i] for r in values],[r[j] for r in values]),4)
        except StatisticsError:
            return None
    return [[corr(i,j) for j in (2,3,4)] for i in (0,1)]
