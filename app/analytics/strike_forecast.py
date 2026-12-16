"""QQQ intraday research only. All returns are log returns over the remaining session."""
from collections import Counter
from datetime import datetime
from math import exp, log, sqrt, pi
from statistics import NormalDist, median

import numpy as np

NORMAL = NormalDist()
VERSION = "qqq-close-1"


def features(sample, session):
    at = datetime.fromisoformat(sample["at"])
    chain = sample["chain"]
    spot = chain["underlying_price"]
    day = session.session_date.isoformat()
    observed = datetime.fromisoformat(sample["spot_time"])
    if not (chain["underlying_symbol"] == "QQQ" and 0 < spot < 1e6
            and session.market_open <= observed <= at < session.market_close
            and (at-observed).total_seconds() <= 90):
        raise ValueError("Invalid underlying")
    remaining = (session.market_close-at).total_seconds()
    ivs, gamma, volume = [], Counter(), Counter()
    bid = ask = 0
    strikes = set()
    for q in chain["contracts"]:
        c = q["contract"]
        k = c["strike"]
        quoted = datetime.fromisoformat(q["quote_timestamp"])
        if not (c["underlying_symbol"] == "QQQ" and c["multiplier"] == 100 and
                session.market_open <= quoted <= at and (at-quoted).total_seconds() <= 120
                and 0 < q["bid"] <= q["ask"] and 0 < k < 1e6):
            continue
        strikes.add(k)
        if c["expiration"] != day:
            continue
        vol = q.get("implied_volatility")
        if not vol or not .01 <= vol <= 3:
            continue
        if abs(log(k/spot)) <= .02:
            ivs.append((abs(k-spot),vol))
            bid += q["bid_size"]
            ask += q["ask_size"]
        # Unsigned Black-Scholes gamma times open interest. Dealer side is unknown.
        scale = vol*sqrt(remaining/(365*86400))
        d1 = log(spot/k)/scale + scale/2
        if q.get("open_interest"):
            gamma[k] += exp(-d1*d1/2)/(sqrt(2*pi)*spot*scale)*100*q["open_interest"]
        if q.get("volume"):
            volume[k] += q["volume"]
    return dict(at=at.timestamp(), observed=observed.timestamp(), spot=spot,
                end=session.market_close.timestamp(), day=day, remaining=remaining,
                iv=median([v for _,v in sorted(ivs)[:6]]) if len(ivs)>=2 else None,
                pressure=(bid-ask)/(bid+ask) if bid+ask else None,
                gamma=max(gamma,key=gamma.get) if sum(gamma.values()) else None,
                volume_peak=max(volume,key=volume.get) if volume else None,
                volume=sample.get("share_volume"), strikes=sorted(strikes))


def intraday(rows):
    # Only consecutive observations. Never allocate opening cumulative volume to one price.
    prices = [rows[-1]["spot"]]
    weighted = shares = 0
    for a,b in reversed(list(zip(rows,rows[1:]))):
        if not 240 <= b["at"]-a["at"] <= 360 or b["day"] != a["day"]:
            break
        prices.append(a["spot"])
        if a["volume"] is not None and b["volume"] is not None:
            delta = b["volume"]-a["volume"]
            if delta > 0:
                weighted += delta*(a["spot"]+b["spot"])/2
                shares += delta
    return np.diff(np.log(prices[::-1])), weighted/shares if shares else None


def fit(training, x):
    """Ridge regression with a zero-mean Gaussian prior, equal total weight per day."""
    days = Counter(row[0] for row in training)
    if len(days)<20:
        return None
    a = np.array([row[1] for row in training])
    w = np.array([1/days[row[0]] for row in training])
    y = np.array([row[2] for row in training])
    return float(x @ np.linalg.solve((a.T*w)@a+10*np.eye(len(x)), (a.T*w)@y))


def predict(rows, training, seed):
    f = rows[-1]
    spot = f["spot"]
    returns, vwap = intraday(rows)
    steps = f["remaining"]/300
    implied = f["iv"]*sqrt(f["remaining"]/(365*86400)) if f["iv"] else None
    realized = None
    if len(returns)>=6:
        # Fixed-parameter GARCH(1,1) proxy, with variance reverting to session variance.
        base = float(np.mean(returns**2))
        variance = base
        for r in returns:
            variance = .04*base + .10*r*r + .86*variance
        realized = sqrt(steps*(base+(variance-base)*(.96**steps)))
    sigmas = [v for v in (implied,realized) if v and v>1e-7]
    if not sigmas or not f["strikes"]:
        return None
    # Estimate variance weights from settled sessions only, shrunk towards equal weights.
    pairs = [r[3] for r in training if len(r)>3 and r[3] is not None]
    weight = .5
    if len({r[0] for r in training if len(r)>3 and r[3] is not None})>=20:
        iv_error,rv_error = np.mean(pairs,axis=0)
        weight = float((rv_error+.05)/(iv_error+rv_error+.10))
    sigma = (sqrt(weight*implied**2+(1-weight)*realized**2)
             if len(sigmas)==2 else sigmas[0])
    momentum = float(sum(returns[-3:]))
    fade = log(vwap/spot) if vwap else 0
    x = np.clip([1, momentum/sigma, fade/sigma, f["pressure"] or 0,
                 (f.get("peers") or 0)/sigma, steps/78], -3,3)
    drift = fit(training,x)
    mu = 0 if drift is None else sigma*float(np.clip(drift,-.5,.5))
    # Exact extrema conditional on the endpoint under a constant-volatility Brownian bridge.
    rng = np.random.default_rng(seed)
    terminal = rng.normal(mu,sigma,8192)
    spread = np.sqrt(terminal**2+2*sigma**2*rng.exponential(size=len(terminal)))
    low, high = np.sort((terminal-spread)/2), np.sort((terminal+spread)/2)
    grid = []
    for k in f["strikes"]:
        barrier = log(k/spot)
        below = NORMAL.cdf((barrier-mu)/sigma)
        touch = (low.searchsorted(barrier)/len(low) if k<spot else
                 1-high.searchsorted(barrier)/len(high) if k>spot else 1.)
        estimates = [NORMAL.cdf(barrier/s) for s in sigmas]
        grid.append(dict(strike=k, below=below, above=1-below, touch=float(touch),
                         implied=estimates[0] if implied else None,
                         dispersion=max(estimates)-min(estimates) if len(estimates)>1 else None))
    bands = {}
    for level in (50,80,95):
        width = NORMAL.inv_cdf(.5+level/200)*sigma
        bands[str(level)] = [spot*exp(mu-width),spot*exp(mu+width)]
    return dict(version=VERSION, grid=grid, median=spot*exp(mu), bands=bands,
                sigma=sigma, implied=implied, realized=realized, vwap=vwap,
                momentum=momentum if len(returns)>=3 else None, vector=x.tolist(),
                iv_weight=weight if len(sigmas)==2 else int(bool(implied)), learned=drift is not None, regime=("insufficient" if len(returns)<3 else
                "rising" if momentum>sigma*.25 else "falling" if momentum<-sigma*.25 else "mixed"))


def score(f, close):
    spot = f["spot"]
    losses, baseline, bins = [], [], []
    for row in f["grid"]:
        k = row["strike"]
        actual = int(close<k)
        losses.append((row["below"]-actual)**2)
        baseline.append((int(spot<k)-actual)**2)
        bins.append((row["below"],actual))
    return dict(error=abs(f["median"]-close), absolute=abs(spot-close),
                squared=(f["median"]-close)**2, brier=sum(losses)/len(losses),
                baseline=sum(baseline)/len(baseline), bins=bins,
                coverage=int(f["bands"]["80"][0]<=close<=f["bands"]["80"][1]))
