"""Scenario diagnostics for completed QQQ paper fills. No inference or broker traffic."""
from datetime import date
from functools import lru_cache
import numpy as np

from app.analytics import desk_models, qqq_lab, research_models
from app.data.option_identity import parse_option_symbol
from app.market_calendar import get_market_session, MarketCalendar


@lru_cache(maxsize=256)
def close_time(day):
    s=get_market_session(MarketCalendar.NYSE,date.fromisoformat(day))
    return s.market_close.timestamp() if s else None


def contract(row, *, root_symbol="QQQ"):
    x=row["x"]
    legs=[]
    for (symbol,sign),iv in zip(x["legs"],x["ivs"],strict=True):
        q=parse_option_symbol(symbol)
        if (root_symbol not in ("QQQ","NDXP") or q.root!=root_symbol or str(q.expiration)!=row["day"] or sign not in (-1,1)
                or not 0<iv<10):
            raise ValueError("Nonstandard input")
        legs.append(dict(kind=q.option_type,strike=float(q.strike),units=100*sign,iv=iv))
    # Final cost includes exit information. Use only the original opening assumption.
    cash=x["cash"]-2*x["opening_cost"]
    seconds=close_time(row["day"])-row["entered"]
    if not legs or not np.isfinite([cash,x["spot"],seconds]).all() or x["spot"]<=0 or not 0<seconds<=23400:
        raise ValueError("Invalid scenario")
    return dict(day=row["day"],style=row["style"],spot=x["spot"],legs=legs,
                minutes=seconds/60,cash=cash,risk=row["risk"],realized=row["net"])


def stress(c):
    sim=desk_models.paths(c["spot"],c["minutes"]/(365*1440),
                          float(np.mean([l["iv"] for l in c["legs"]])),0,1251,2048)
    out={}
    for name,prices in sim.items():
        pnl=desk_models.payoff(c["legs"],prices,c["cash"])
        out[name]=dict(mean=float(pnl.mean()),p05=float(np.quantile(pnl,.05)))
    return out


def regimes(days):
    """Research input: ascending completed closes and realized intraday variances."""
    if len(days)<7:
        return None
    p=np.array([d["spot"] for d in days],float)
    rv=np.array([d["rv"] for d in days],float)
    if (not np.isfinite(p).all() or not np.isfinite(rv).all() or np.min(p)<=0
            or np.min(rv)<0 or any(a["day"]>=b["day"] for a,b in zip(days,days[1:]))):
        raise ValueError("Invalid chronology or observations")
    returns=np.diff(np.log(p))
    mu=0.
    var=noise=max(float(np.var(returns[:6])),1e-10)
    for z in returns:
        var+=.05*noise
        gain=var/(var+noise)
        mu+=gain*(z-mu)
        var*=1-gain
    return dict(hmm=desk_models.regime(returns.tolist()),kalman_log_return=float(mu),
                volatility=research_models.realized(days),absolute_tail95=qqq_lab.extreme(returns))


def scenarios(rows):
    result=[]
    for r in rows:
        try:
            c=contract(r)
            c["stress"]=stress(c)
            result.append(c)
        except (KeyError,ValueError,TypeError,OverflowError):
            continue
    return result



def preview(root,start,end):
    import json
    from datetime import datetime
    from pathlib import Path
    from review.qqq_edge import ET, FILE, STUDY, ARMS, load, summary
    if end>=datetime.now(ET).date() or start>end or (end-start).days>366:
        raise ValueError("Completed dates only")
    data={}
    for name,arms in ((FILE,("QQQ",)),(STUDY,ARMS)):
        portfolios,_=load(root,name,arms,start,end)
        for arm,rows in (portfolios or {}).items():
            cases=scenarios(rows)
            if cases:
                data[arm]=dict(cases=cases,summary=summary(rows))
    if not data:
        raise ValueError("No eligible QQQ fills with verified opening inputs")
    payload=json.dumps(data,allow_nan=False).replace("<","\\u003c")
    return Path(__file__).with_name("qqq_replay.html").read_text().replace("__PAYLOAD__",payload)


if __name__=="__main__":
    import argparse
    from pathlib import Path
    parser=argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("start",type=date.fromisoformat)
    parser.add_argument("end",type=date.fromisoformat)
    args=parser.parse_args()
    print(preview(args.root,args.start,args.end))
