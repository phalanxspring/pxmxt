"""Private research calculations. Inputs must be point-in-time observations."""
from collections import defaultdict
from math import isfinite, log, sqrt

import numpy as np
from scipy.optimize import least_squares, minimize
from scipy.signal import lfilter

from app.expiration_time import resolve_expiration_timing


def curve(k, params):
    a, b, rho, m, width = params
    x = k-m
    return a+b*(rho*x+np.hypot(x, width))


def fit_slice(k, iv, years):
    """Raw SVI fitted to annualized variance. Reject implausible fits on observed support."""
    if np.any(iv>4) or not np.isfinite(iv).all() or len(k)<7 or np.ptp(k)<.005 or not 0<years<=1:
        return None
    fit = least_squares(lambda p: curve(k,p)-iv**2,
                        [np.median(iv)**2, .1, -.3, 0., .05],
                        bounds=([0,0,-.995,-1,.0001],[25,100,.995,1,2]),
                        max_nfev=150, loss="soft_l1", f_scale=.005)
    if not fit.success:
        return None
    _, b, rho, m, width = fit.x
    grid = np.linspace(min(k),max(k),101)
    w = years*curve(grid,fit.x)
    if np.min(w)<=0 or b*years*(1+abs(rho))>=2:
        return None
    hyp = np.hypot(grid-m,width)
    first = years*b*(rho+(grid-m)/hyp)
    second = years*b*width**2/hyp**3
    density = (1-grid*first/(2*w))**2 - first**2*(1/w+.25)/4 + second/2
    rmse = np.mean((np.sqrt(curve(k,fit.x))-iv)**2)**.5
    if np.min(density)<-1e-8 or rmse>.05:
        return None
    return fit.x, float(rmse)


def surface(chain, at, carry):
    buckets = defaultdict(dict)
    for q in chain.contracts:
        c = q.contract
        if not q.implied_volatility or not q.bid or q.ask>2*q.bid:
            continue
        # Prefer the OTM side. Each strike contributes at most once.
        priority = (c.option_type==("put" if c.strike<chain.underlying_price else "call"),
                    -(q.ask-q.bid)/q.bid)
        old = buckets[c.expiration].get(c.strike)
        if not old or old[0]<priority:
            buckets[c.expiration][c.strike] = priority,q
    rows = []
    accepted = []
    for expiry, group in sorted(buckets.items()):
        quotes = [item[1] for _,item in sorted(group.items())]
        try:
            t = resolve_expiration_timing(quotes[0].contract,evaluated_at=at).time_to_expiry
        except ValueError:
            continue
        k = np.array([log(q.contract.strike/chain.underlying_price)-carry*t for q in quotes])
        iv = np.array([q.implied_volatility for q in quotes])
        fit = fit_slice(k,iv,t)
        if not fit:
            continue
        params,rmse = fit
        for lo,hi,old,years in accepted:
            left,right = max(lo,k[0]),min(hi,k[-1])
            grid = np.linspace(left,right,51)
            if left<=right and np.any(t*curve(grid,params)+1e-9 < years*curve(grid,old)):
                break
        else:
            accepted.append((k[0],k[-1],params,t))
            fitted = np.sqrt(curve(k,params))
            rows.append(dict(expiry=str(expiry),rmse=rmse,points=[
                dict(strike=q.contract.strike,kind=q.contract.option_type,iv=q.implied_volatility,
                     fitted=float(f)) for q,f in zip(quotes,fitted)]))
    return rows


def realized(days):
    """HAR on intraday realized variances and Gaussian GARCH on last-to-last returns."""
    out = dict(sessions=len(days),har=None,garch=None)
    if len(days)<45:
        return out
    rv = np.array([x["rv"] for x in days])
    def factors(i):
        return [1,rv[i-1],rv[i-5:i].mean(),rv[i-22:i].mean()]
    x = np.array([factors(i) for i in range(22,len(days))])
    beta = np.linalg.lstsq(x,rv[22:],rcond=None)[0]
    predicted = np.dot(factors(len(days)),beta)
    if predicted>0 and isfinite(predicted):
        out["har"] = sqrt(predicted*252)
    if len(days)<61:
        return out
    r = np.diff(np.log([x["spot"] for x in days]))
    variance = np.var(r)
    if variance<1e-12:
        return out
    residual = (r-r.mean())**2/variance

    def variances(p):
        a,b = p
        return lfilter([1.],[1.,-b],1-a-b+a*residual,zi=[b])[0]

    def objective(p):
        v = np.r_[1.,variances(p)[:-1]]
        return (np.log(v)+residual/v).mean() if v.min()>0 else 1e6

    fit = minimize(objective,[.08,.88],method="SLSQP",bounds=[(.001,.995)]*2,
                   constraints={"type":"ineq","fun":lambda p:.998-sum(p)})
    if fit.success and sum(fit.x)<1:
        out["garch"] = sqrt(252*variance*variances(fit.x)[-1])
    return out


def weights(history):
    """Shrink inverse historical MAE toward equal weighting across matched marks."""
    n = sum(day["count"] for day in history)
    if n<100 or sum(day["count"]>0 for day in history)<5:
        return None
    errors = np.sum([day["errors"] for day in history],axis=0)/n
    inverse = 1/np.maximum(errors,.0001)
    return (.8*inverse/inverse.sum()+.2/len(inverse)).tolist()


def fill_calibration(observations, cutoff):
    """Offline only. A single comparable cohort of full-fill outcomes, including misses."""
    eligible = [x for x in observations if x["resolved"]<=cutoff]
    if len(eligible)<100 or any(type(x["filled"]) is not bool for x in eligible):
        return None
    n = len(eligible)
    p = sum(x["filled"] for x in eligible)/n
    z = 1.96
    half = z*sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    center = (p+z*z/(2*n))/(1+z*z/n)
    return dict(count=n,rate=p,low=max(0,center-half),high=min(1,center+half))
