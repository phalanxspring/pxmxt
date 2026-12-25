"""Independent 0DTE experiments. One unit, point-in-time quotes, no broker path."""
from dataclasses import dataclass
from itertools import permutations
import math
from statistics import NormalDist

from app.analytics.expected_value import expected_call_intrinsic, expected_put_intrinsic
from app.analytics.spreads import STRATEGIES, analyze_spread
from app.data.option_identity import parse_option_symbol

STYLES=tuple(STRATEGIES)+("long_call","long_put","short_call","short_put")
ROOTS={"QQQ":"QQQ","NDX":"NDXP"}
COST=3.30  # $0.65 fee plus $1 slippage per leg each way


@dataclass(frozen=True)
class Contract:
    name: str
    strike: float
    right: str
    bid: float
    ask: float
    iv: float
    at: float
    size: int

    def eligible(self,symbol,day,now):
        identity=parse_option_symbol(self.name)
        return (identity.root==ROOTS[symbol] and identity.expiration==day
                and identity.option_type==self.right and float(identity.strike)==self.strike
                and 0<=now-self.at<=15 and self.size>=1
                and 0<self.bid<=self.ask<math.inf and .001<=self.iv<=5
                and (self.ask-self.bid)<=.075*(self.ask+self.bid))


def impact(bid,ask,size):
    """Uncalibrated dollars per side, beyond crossing displayed prices."""
    return round(max(1,(ask-bid)*10*(2 if size==1 else 1)),2)


def scenario(style,buy,sell,spot,seconds):
    """One common lognormal terminal distribution per candidate, zero carry."""
    legs=[(q,sign) for q,sign in ((buy,1),(sell,-1)) if q]
    if style=="short_call" or len(legs)==2 and abs(buy.at-sell.at)>2:
        return None
    costs=round(sum(1.30+2*impact(q.bid,q.ask,q.size) for q,_ in legs),2)
    cash=round(100*((sell.bid if sell else 0)-(buy.ask if buy else 0)),2)
    right=legs[0][0].right
    if buy and sell:
        spread=analyze_spread(style,buy.strike,sell.strike,buy.ask,sell.bid)
        risk=spread.max_loss+costs
        gain=spread.max_profit-costs
        rising=style.startswith("bull")
        breakeven=spread.breakeven+(1 if rising else -1)*costs/100
    elif buy:
        risk=costs-cash
        gain=None if right=="call" else buy.strike*100-risk
        rising=right=="call"
        breakeven=buy.strike+(risk/100 if rising else -risk/100)
    else:
        gain=cash-costs
        risk=sell.strike*100-gain
        rising=True
        breakeven=sell.strike-gain/100
    if not 0<risk<=500 or gain is not None and gain<risk*.20 or breakeven<=0:
        return None
    sigma=sum(q.iv for q,_ in legs)/len(legs)
    t=seconds/(365*86400)
    z=(math.log(spot/breakeven)-sigma**2*t/2)/(sigma*math.sqrt(t))
    pop=NormalDist().cdf(z if rising else -z)
    if pop<.60:
        return None
    intrinsic=expected_call_intrinsic if right=="call" else expected_put_intrinsic
    ev=cash-costs+100*sum(sign*intrinsic(spot=spot,strike=q.strike,time_to_expiry=t,
        volatility=sigma,risk_free_rate=0,dividend_yield=0) for q,sign in legs)
    if not math.isfinite(ev) or ev < -risk-.001 or gain is not None and ev>gain+.001:
        return None
    return dict(spot=spot,ivs=[q.iv for q,_ in legs],strategy=style,legs=[[q.name,s] for q,s in legs],cash=cash,cost=costs,
                risk=round(risk,2),gain=None if gain is None else round(gain,2),
                pop=round(pop,5),ev=round(ev,2),target=round(.30*(gain if gain is not None else risk),2),
                stop=round(.25*risk,2),oldest=min(q.at for q,_ in legs))


def screen(symbol,session,now,spot,spot_at,contracts):
    end=session.market_close.timestamp()
    if (not session.market_open.timestamp()<=now<end-1200
            or not 0<=now-spot_at<=15 or not 0<spot<math.inf):
        return {}
    quotes=[q for q in contracts if q.eligible(symbol,session.session_date,now)]
    if len(quotes)>160 or len({q.name for q in quotes})!=len(quotes):
        raise ValueError("Ambiguous or oversized chain")
    best={}
    def consider(style,buy,sell):
        try:
            x=scenario(style,buy,sell,spot,end-now)
        except (ArithmeticError,ValueError):
            return
        if x:
            x["oldest"]=min(x["oldest"],spot_at)
            def score(item):
                return .7*item["pop"]+.3*math.tanh(item["ev"]/item["risk"])
            if style not in best or score(x)>score(best[style]):
                best[style]=x
    for q in quotes:
        consider("long_"+q.right,q,None)
        consider("short_"+q.right,None,q)
    for a,b in permutations(quotes,2):
        if a.right!=b.right or a.strike==b.strike:
            continue
        style=("bull_" if a.strike<b.strike else "bear_")+a.right
        consider(style,a,b)
    return best
