"""QQQ research scenarios. Prices per share, exposures per one strategy unit."""
from math import exp, sqrt, log, isfinite
from statistics import mean

import numpy as np
from scipy.special import ndtr

from app.analytics.pricing import black_scholes
from app.analytics.ranking import dollar_score


def lattice(kind, spot, strike, t, iv, rate, payments=(), steps=128):
    """Escrowed cash dividend approximation. Check exercise immediately before each payment."""
    if (kind not in ("call","put") or min(t,iv,spot,strike)<=0 or not 2<=steps<=512
            or not all(map(isfinite,(spot,strike,t,iv,rate)))):
        raise ValueError("Invalid tree")
    dt = t/steps
    cash = np.zeros(steps+1)
    for when,amount in payments:
        if not (0<when<=t and 0<amount<spot):
            raise ValueError("Invalid dividend")
        cash[max(0,int(when/dt)-1)] += amount*exp(-rate*when)
    pv = cash[::-1].cumsum()[::-1]
    adjusted = spot-pv[0]
    u = iv*sqrt(dt)
    p = (exp(rate*dt)-exp(-u))/(exp(u)-exp(-u))
    if adjusted<=0 or not 0<p<1:
        raise ValueError("Unstable tree")
    sign = 1 if kind=="call" else -1
    nodes = adjusted*np.exp(u*np.arange(-steps,steps+1))
    values = np.maximum(0,sign*(nodes[::2]-strike))
    for i in range(steps-1,-1,-1):
        intrinsic = sign*(nodes[steps-i:steps+i+1:2]+pv[i]*exp(rate*i*dt)-strike)
        values = np.maximum(intrinsic,exp(-rate*dt)*((1-p)*values[:-1]+p*values[1:]))
    return float(values[0])


def sensitivities(kind,spot,strike,t,iv,r):
    """Central differences. Charm/color advance the clock. Volatility is a decimal."""
    def bs(s=spot,v=iv,tau=t):
        return black_scholes(kind,s,strike,tau,v,r,0.)
    g = bs()
    h = min(.0001,iv/10)
    dt = min(t/10,1/(365*1440))
    ds = min(spot*.0001,spot*iv*sqrt(t)*.05)
    up,down = bs(v=iv+h),bs(v=iv-h)
    later,earlier = bs(tau=t-dt),bs(tau=t+dt)
    return dict(delta=g.delta,gamma=g.gamma,vega=g.vega,theta=g.theta,rho=g.rho,
                vanna=(up.delta-down.delta)/(2*h),vomma=(up.vega-down.vega)/(2*h),
                zomma=(up.gamma-down.gamma)/(2*h),speed=(bs(spot+ds).gamma-bs(spot-ds).gamma)/(2*ds),
                charm=(later.delta-earlier.delta)/(2*dt),color=(later.gamma-earlier.gamma)/(2*dt))


def tail(pnl, level=.99):
    """Average worst tail with fractional boundary mass, including discrete payoffs."""
    loss = np.sort(-np.asarray(pnl,dtype=float))[::-1]
    if not len(loss) or not np.isfinite(loss).all() or not 0<level<1:
        raise ValueError("Invalid scenario")
    n = round((1-level)*len(loss),10)
    i = int(n)
    return dict(var=float(loss[int(np.ceil(n))-1]),
                es=float((loss[:i].sum()+(n-i)*loss[min(i,len(loss)-1)])/n))


def regime(returns):
    """Three-state Gaussian HMM filter with fixed persistence. Never smooth using future data."""
    if len(returns)<6:
        return None
    r = np.array(returns[-78:])
    scale = max(.0001,float(np.sqrt(np.mean(r*r))))
    weights = np.ones(3)/3
    for value in r/scale:
        prior = .85*weights+.05
        likelihood = np.exp(-.5*(value-np.array([-.75,0,.75]))**2)
        weights = likelihood*prior
        weights /= weights.sum()
    return dict(zip(("falling","range","rising"),weights.tolist()))


def paths(spot,t,vol,rate,seed,paths=4096):
    """Paired risk-neutral Euler scenarios with fixed stress parameters, not calibrated prices."""
    rng = np.random.default_rng(seed)
    dt = t/32
    variance = np.full(paths,vol**2,dtype=float)
    base = np.zeros(paths)
    stochastic = base.copy()
    jumps = base.copy()
    for _ in range(32):
        z,w,b = rng.standard_normal((3,paths))
        v = np.maximum(variance,0)
        base += (rate-.5*vol**2)*dt+vol*sqrt(dt)*z
        stochastic += (rate-.5*v)*dt+np.sqrt(v*dt)*z
        variance += 3*(vol**2-v)*dt+.35*np.sqrt(v*dt)*(-.65*z+sqrt(1-.65**2)*w)
        count = rng.poisson(2*dt,paths)
        jumps += -.025*count+.04*np.sqrt(count)*b-2*dt*(exp(-.025+.04**2/2)-1)
    return {k:spot*np.exp(v) for k,v in (("flat",base),("Heston",stochastic),
                                          ("Merton",base+jumps),("Bates",stochastic+jumps))}


def payoff(legs,prices,cash):
    result = np.full_like(prices,cash,dtype=float)
    for leg in legs:
        sign = 1 if leg["kind"]=="call" else -1
        result += leg["units"]*np.maximum(0,sign*(prices-leg["strike"]))
    return result


def evidence_score(pop,ev,risk,es,liquidity,gap):
    if risk<=0 or not all(map(isfinite,(pop,ev,risk,es,liquidity,gap))):
        raise ValueError("Unbounded or unknown exposure")
    clamp = lambda x: max(0.,min(1.,x))
    return round(25*clamp(pop)+.20*dollar_score(ev)+15*clamp(.5+ev/risk)
                 +15*clamp(1-es/risk)+15*clamp(liquidity)+10*clamp(1-gap),2)


def revalue(leg,spots,horizon,vol_shock):
    """Full European repricing at a common horizon before the earliest expiration."""
    t = leg["t"]-horizon
    k = leg["strike"]
    sign = 1 if leg["kind"]=="call" else -1
    if t<=0:
        return np.maximum(0,sign*(spots-k))
    vol = leg["iv"]*np.exp(vol_shock)*sqrt(t)
    discounted = k*exp(-leg["rate"]*t)
    d = np.log(spots/discounted)/vol-vol/2
    return sign*(spots*ndtr(sign*(d+vol))-discounted*ndtr(sign*d))


def portfolio(spot,book,trade,seed,budget,peers=None,commission=0.):
    """Correlated underlying/volatility shocks. No account identifiers or routing."""
    all_legs = book+trade
    options = [l for l in all_legs if l["kind"] not in ("stock","peer")]
    horizon = min(1/365,min(l["t"] for l in options))
    rng = np.random.default_rng(seed)
    z,w = rng.normal(size=(2,8192))
    spots = spot*np.exp(mean(l["iv"] for l in options)*sqrt(horizon)*z)
    shock = .12*(-.65*z+sqrt(1-.65**2)*w)
    moves = {}
    if peers:
        names,cov = peers
        # Conditional Gaussian peer residuals with the same QQQ shock as the options book.
        beta = cov[1:,0]/cov[0,0]
        residual = cov[1:,1:]-np.outer(beta,cov[0,1:])
        eps = rng.multivariate_normal(np.zeros(len(beta)),residual,len(z),check_valid="raise")
        changes = np.outer(np.log(spots/spot),beta)+eps*sqrt(252*78*horizon)
        moves = dict(zip(names[1:],np.expm1(changes).T))
    def change(legs):
        pnl = np.zeros(len(z))
        for leg in legs:
            if leg["kind"]=="peer":
                pnl += leg["units"]*leg["mark"]*moves[leg["root"]]
            elif leg["kind"]=="stock":
                pnl += leg["units"]*(spots-spot)
            else:
                pnl += leg["units"]*(revalue(leg,spots,horizon,shock)-leg["mark"])
        return pnl
    old,extra = change(book),change(trade)-commission
    before,after = tail(old),tail(old+extra)
    quantities = [n for n in range(1,11) if tail(old+n*extra)["es"]<=budget]
    return dict(before=before,after=after,increment=after["es"]-before["es"],
                hours=horizon*8760,within_budget=quantities)
