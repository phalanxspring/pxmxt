"""Frozen-candidate QQQ portfolio drawdown and correlated stress replay."""
from contextlib import closing
from datetime import date, datetime
import json
from pathlib import Path
import sys

from app.analytics.pricing import black_scholes
from review import qqq_edge as edge
from review.qqq_delay import receipt
from review.qqq_scenarios import contract, close_time

SHOCKS = (-.02,-.01,0,.01,.02)


def snapshot(rows,at,spot):
    """Reprice concurrent legs at one common spot. IV is frozen at each entry."""
    delta = gamma = vega = 0.
    pnl = {shock:0. for shock in SHOCKS}
    for r in rows:
        years = (close_time(r["day"])-at)/(365*86400)
        if not (years>0 and spot>0):
            raise ValueError("Invalid snapshot")
        c = r["contract"]
        for shift in pnl:
            pnl[shift] += c["cash"]
        for q in c["legs"]:
            units = q["units"]
            g = black_scholes(q["kind"],spot,q["strike"],years,q["iv"])
            delta += units*g.delta
            gamma += units*g.gamma
            vega += units*g.vega/100
            for shift in pnl:
                shocked = black_scholes(q["kind"],spot*(1+shift),q["strike"],years,
                                        q["iv"]+(.05 if shift else 0))
                pnl[shift] += units*shocked.price
    return dict(delta=delta,gamma=gamma,vega=vega,worst_loss=max(0,-min(pnl.values())),
                gross=sum(r["risk"] for r in rows))


def simulate(rows, cap=None, adaptive=False):
    active,kept = [],[]
    peaks = dict.fromkeys(("delta","gamma","vega","worst_loss","gross"),0.)
    vetoes = {"gross":0,"stress":0}
    day = None
    realized = 0.
    for r in sorted(rows,key=lambda r:(r["entered"],r["slot"],r["style"])):
        if day!=r["day"]:
            active = []
            realized = 0.
            day = r["day"]
        at = r["entered"]
        realized += sum(a["net"] for a in active if a["closed"]<=at)
        active = [a for a in active if a["closed"]>at]
        current = active+[r]
        # Losses already realized today reduce the budget. Gains never increase it.
        budget = cap if cap is not None else float("inf")
        if adaptive:
            budget = max(0,budget+min(realized,0))
        if sum(a["risk"] for a in current)>budget:
            vetoes["gross"] += 1
            continue
        state = snapshot(current,at,r["contract"]["spot"])
        if adaptive and state["worst_loss"]>budget*.75:
            vetoes["stress"] += 1
            continue
        for k,v in state.items():
            peaks[k] = max(peaks[k],abs(v))
        active = current
        kept.append(r)
    stats = edge.summary(sorted(kept,key=lambda r:r["closed"]))
    return dict(kept=len(kept),vetoes=vetoes,net=stats.get("net"),win_rate=stats.get("win_rate"),
                drawdown=stats.get("closed_drawdown"),
                stressed=stats.get("extra_cents_per_leg_each_way",{}).get("1"),
                peaks={k:round(v,4) for k,v in peaks.items()} if kept else None)


def study(root,start,end):
    if not start<=end<datetime.now(edge.ET).date() or end>date(2026,12,29):
        raise ValueError("Outside completed history")
    out = {}
    for name,arms in ((edge.FILE,("QQQ",)),(edge.STUDY,edge.ARMS)):
        groups,coverage = edge.load(root,name,arms,start,end)
        with closing(edge.read(root/name)) as db:
            for arm in arms:
                signals = {(d,s,t):(at,x) for d,s,t,at,x in db.execute(
                    "SELECT day,style,slot,decided,terms FROM signals "
                    "WHERE symbol=? AND day BETWEEN ? AND ? AND state='entered'",
                    (arm,str(start),str(end)))}
                rows = []
                for r in groups[arm]:
                    try:
                        at,raw = signals[r["day"],r["style"],r["slot"]]
                        receipt(r,at,json.loads(raw))
                        rows.append(dict(r,contract=contract(r)))
                    except (ValueError,KeyError,TypeError,OverflowError):
                        continue
                policies = {"Recorded":simulate(rows)}
                for cap in (500,750,1000):
                    for adaptive in (False,True):
                        label = ("Adaptive" if adaptive else "Fixed")+f" ${cap}"
                        policies[label] = simulate(rows,cap,adaptive)
                out[arm] = dict(coverage=coverage[arm],invalid=len(groups[arm])-len(rows),
                                sessions=len({r["day"] for r in rows}),policies=policies)
    return out


if __name__=="__main__":
    print(json.dumps(study(Path(sys.argv[1]),date.fromisoformat(sys.argv[2]),
                           date.fromisoformat(sys.argv[3])),indent=2,allow_nan=False))
