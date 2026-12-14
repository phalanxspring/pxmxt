"""Paired risk-neutral stress paths. No broker or learning side effects."""
from datetime import timedelta
from math import exp, sqrt

import numpy as np
from scipy.special import ndtr

from app.expiration_time import resolve_expiration_timing
from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import exchange_date

YEAR = 365*86400
PATHS = 10000


def checkpoints(at,end):
    """Wall clock advances through closures. Observe exits only in session."""
    day = exchange_date(at)
    points = []
    while day <= exchange_date(end):
        session = get_market_session(MarketCalendar.NYSE,day)
        if session:
            start = max(at,session.market_open)
            close = min(end,session.market_close)
            if close>start:
                if start>at:
                    points.append(start)
                steps = max(2,min(26,round(64/((end-at).days+1))))
                points.extend(start+(close-start)*i/steps for i in range(1,steps))
                points.append(close)
        day += timedelta(days=1)
    return [((x-at).total_seconds()/YEAR,x<end and x<get_market_session(
        MarketCalendar.NYSE,exchange_date(x)).market_close) for x in points]


def simulate(chain, row, at, policy, target, stop, event, paths=PATHS):
    by_id = {q.contract.contract_symbol:q for q in chain.contracts}
    legs = [(by_id[l["id"]],l["side"]) for l in row["legs"]]
    timing = resolve_expiration_timing(legs[0][0].contract,evaluated_at=at)
    t = timing.time_to_expiry
    steps = checkpoints(at,timing.valuation_expiry_at)
    if not steps or t<=0 or any(not q.implied_volatility for q,_ in legs):
        raise ValueError("Unavailable valuation")
    r, dividend = policy["risk_free_rate"],policy["dividend_yield"]
    spot = chain.underlying_price
    sigma = np.mean([q.implied_volatility for q,_ in legs])
    if not 0<sigma<=3:
        raise ValueError("Out of scenario range")
    units = legs[0][0].contract.multiplier
    fee = row["commission"]
    cash = -sum(l["side"]*l["entry"]*units for l in row["legs"])-fee
    strikes = [q.contract.strike for q,_ in legs]
    call = legs[0][0].contract.option_type=="call"
    sign = 1 if call else -1
    bounded = len(legs)==2 or not call
    maximum = None
    if bounded:
        maximum = max(cash+sum(s*max(0,sign*(x-q.contract.strike))*units for q,s in legs)
                      for x in (0,*strikes))
    threshold = maximum*target/100 if bounded and maximum>0 else None
    limit = -row["maximum_loss"]*stop/100
    spread = sum((q.ask-q.bid)*units for q,_ in legs)
    size = min(q.ask_size if side==1 else q.bid_size for q,side in legs)
    liquidity = dict(size=size,half_spread=spread/2,
                     volume=[q.volume for q,_ in legs],interest=[q.open_interest for q,_ in legs],
                     close_size=min(q.bid_size if s==1 else q.ask_size for q,s in legs))
    if not size or not liquidity["close_size"]:
        raise ValueError("No two-sided size")

    def path(dynamic,jumps):
        rng = np.random.default_rng(3411)
        jumps_rng = np.random.default_rng(3412)
        prices = np.full(paths,spot,dtype=float)
        var = np.full(paths,sigma**2)
        hit = np.zeros(paths,dtype=bool)
        stopped = hit.copy()
        touched = hit.copy()
        exit_value = np.zeros(paths)
        worst = np.zeros(paths)
        elapsed = 0.
        previous = 0.
        intensity = (12 if event else 2) if jumps else 0.
        mu,sd = -.025,.04
        for clock,tradable in steps:
            dt = clock-previous
            previous = clock
            z,other,shock = rng.standard_normal((3,paths))
            v = np.maximum(var,0.)
            jump = 0.
            if jumps:
                count = jumps_rng.poisson(intensity*dt,paths)
                jump = mu*count+sd*np.sqrt(count)*shock-intensity*dt*(exp(mu+sd**2/2)-1)
            prices *= np.exp((r-dividend-.5*v)*dt+np.sqrt(v*dt)*z+jump)
            if dynamic:
                var += 3*(sigma**2-v)*dt+.35*np.sqrt(v*dt)*(-.65*z+sqrt(1-.65**2)*other)
            if not tradable:
                continue
            remaining = t-clock
            if remaining<=0:
                continue
            pnl = cash-fee
            for q,side in legs:
                strike = q.contract.strike
                vol = np.sqrt(np.maximum(var,1e-8)*remaining)
                d2 = (np.log(prices/strike)+(r-dividend)*remaining)/vol-vol/2
                price = sign*(prices*exp(-dividend*remaining)*ndtr(sign*(d2+vol))
                              -strike*exp(-r*remaining)*ndtr(sign*d2))
                crossed = np.maximum(0, price-side*(q.ask-q.bid)/2)
                pnl = pnl+side*crossed*units
            active = ~(hit|stopped)
            for strike in strikes:
                touched |= ((prices-strike)*(spot-strike)<=0)
            worst = np.where(active,np.minimum(worst,pnl),worst)
            gains = active & (pnl>=threshold) if threshold else np.zeros_like(active)
            losses = active & (pnl<=limit)
            elapsed += clock*gains.sum()
            hit |= gains
            stopped |= losses
            exit_value = np.where(gains|losses,pnl,exit_value)
        terminal = cash+sum(s*units*np.maximum(0,sign*(prices-q.contract.strike)) for q,s in legs)
        managed = np.where(hit|stopped,exit_value,terminal)
        worst = np.minimum(worst,managed)
        pop = float(np.mean(terminal>0))
        return dict(pop=pop, sampling_error=1.96*sqrt(pop*(1-pop)/paths),
                    expiry=float(terminal.mean()), managed=float(managed.mean()),
                    target=float(hit.mean()) if threshold else None,stop=float(stopped.mean()),
                    hours=float(elapsed*8760/hit.sum()) if hit.any() else None,
                    touch=float(touched.mean()), downside=float(np.quantile(worst,.05)))

    scenarios = {name:path(dynamic,jumps) for name,dynamic,jumps in [
        ("Constant IV",False,False),("Heston",True,False),("Merton",False,True),("Bates",True,True)]}
    return dict(paths=paths,event=event,scenarios=scenarios,liquidity=liquidity,target=threshold,stop=limit,
                iv=float(sigma),checks=sum(flag for _,flag in steps))
