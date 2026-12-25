"""Prior-session QQQ experiments. All returns are fractions, all prices in USD."""
import math
from statistics import mean

import numpy as np

from app.analytics.desk_models import payoff, tail

CLOCKS = {12: "10:30", 30: "12:00", 54: "14:00", 66: "15:00"}


def observation(day, bars, previous, close, n):
    a = np.asarray(bars, dtype=float)
    if (a.shape != (78, 6) or not np.isfinite(a).all() or
            np.any(a[:, 1:5] <= 0) or np.any(a[:, 5] < 0) or
            np.any(a[:, 2] < np.maximum(a[:, 1], a[:, 4])) or
            np.any(a[:, 3] > np.minimum(a[:, 1], a[:, 4])) or
            not 0 < previous < math.inf or not 0 < close < math.inf):
        raise ValueError("Invalid grid")
    spot = a[n-1, 4]
    later = a[n:]
    path = np.diff(np.log(np.r_[spot, later[:, 4]]))
    move = spot/previous-1
    ret = close/spot-1
    high, low = later[:, 2].max()/spot-1, later[:, 3].min()/spot-1
    adverse = -low if move > 0 else high
    return dict(day=day, move=float(move), ret=float(ret), high=float(high), low=float(low),
                variance=float(path @ path), jump=float(max(abs(path))),
                reversal=int(move != 0 and adverse >= .005),
                flip=int(move*(close/previous-1) < 0))


def nonlinear(moves, variances, labels, move, prior):
    """Ridge logistic update from move magnitude and lagged ten-day realized RMS."""
    all_moves = np.r_[moves, move]/.01
    recent = np.sqrt(np.convolve(variances, np.ones(10)/10, mode="valid"))/.005
    m = all_moves[10:]
    x = np.column_stack((m, abs(m), recent, abs(m)*recent))
    train = x[:-1]
    x = np.clip((x-train.mean(axis=0))/np.maximum(.1, train.std(axis=0)), -3, 3)
    # Fixed intercept, prior odds. Penalize coefficients for short rolling histories.
    bias = math.log(prior/(1-prior))
    beta = np.zeros(4)
    for _ in range(12):
        prob = 1/(1+np.exp(-(bias+x[:-1]@beta)))
        beta += (x[:-1].T@(labels[10:]-prob)-20*beta)/(len(train)+20)
    return float(1/(1+np.exp(-(bias+x[-1]@beta)))), boosted(x,labels[10:],prior)


def predict(history, move):
    # Same clock only. Nonlinear local estimate and independent seasonal baseline.
    if len(history) < 40 or not math.isfinite(move):
        raise ValueError("Insufficient comparable sessions")
    x = np.array([r["move"] for r in history])
    y = np.array([r["reversal"] for r in history])
    v = np.array([r["variance"] for r in history])
    order = np.argsort(abs(x-move), kind="stable")[:30]
    peers = [history[i] for i in order]
    prior = (y.sum()+.5)/(len(y)+1)
    p = (y[order].sum()+10*prior)/(len(order)+10)
    # EWMA conditional second moment blended with matched sessions.
    weights = .94 ** np.arange(len(v))[::-1]
    variance = float((np.average(v, weights=weights)+v[order].mean())/2)
    logistic, ensemble = nonlinear(x,v,y,move,prior)
    return dict(nonlinear=logistic, boosted=ensemble, extreme=extreme([r["ret"] for r in history]),
                base=float(prior), probability=float(p), variance=variance,
                flip=mean(r["flip"] for r in peers),
                jump=mean(int(r["jump"] >= .005) for r in peers),
                outside=bool(move < x.min() or move > x.max()),
                center=mean(r["ret"] for r in peers)), peers


def validate(records):
    errors, trials = [], []
    for i in range(40, len(records)):
        r = records[i]
        f, _ = predict(records[:i], r["move"])
        error = abs(r["ret"]-f["center"])
        # Rolling split-conformal style residual band. Empirical coverage only.
        past = sorted(errors[-60:])
        if len(past) >= 30:
            width = past[math.ceil(.9*(len(past)+1))-1]
            trials.append(dict(day=r["day"], p=f["probability"], y=r["reversal"],
                               brier=(f["probability"]-r["reversal"])**2,
                               boosted=(f["boosted"]-r["reversal"])**2,
                               breach=int(abs(r["ret"])>f["extreme"]) if f["extreme"] is not None else None,
                               nonlinear=(f["nonlinear"]-r["reversal"])**2,
                               baseline=(f["base"]-r["reversal"])**2,
                               covered=int(error <= width), outside=int(f["outside"]),
                               vol_error=abs(math.sqrt(f["variance"])-math.sqrt(r["variance"]))))
        errors.append(error)
    if not trials:
        return None
    def avg(key, rows=trials):
        return mean(t[key] for t in rows)
    bins = []
    for k in range(5):
        group = [t for t in trials if min(4, int(t["p"]*5)) == k]
        if group:
            bins.append([len(group), avg("p", group), avg("y", group)])
    tails = [t for t in trials if t["breach"] is not None]
    return dict(boosted=avg("boosted"),tail_count=len(tails),breach=avg("breach",tails) if tails else None,
                start=trials[0]["day"], count=len(trials), bins=bins,
                nonlinear=avg("nonlinear"), brier=avg("brier"), baseline=avg("baseline"), coverage=avg("covered"),
                error=avg("vol_error"), outside=sum(t["outside"] for t in trials),
                drift=avg("brier", trials[-20:])-avg("brier", trials[:-20]) if len(trials)>=40 else None)


def positioning(rows, spot):
    # Only the observed candidate universe. Count each contract once.
    unique = {l["symbol"]: l for r in rows for l in r["legs"]}
    by_strike = {}
    for leg in unique.values():
        if leg["oi"] is None:
            continue
        strike = leg["strike"]
        weight = abs(leg["greeks"]["gamma"])*spot**2*leg["oi"]
        by_strike[strike] = by_strike.get(strike, 0)+weight
    total = sum(by_strike.values())
    if not total:
        return None
    peak = max(by_strike, key=by_strike.get)
    return dict(peak=peak, share=by_strike[peak]/total, unsigned=total)


def stress(row, spot, peers, forecast):
    legs = row["legs"]
    prices = spot*(1+np.array([p["ret"] for p in peers]))
    cash = row["cash"]-max(0, .65*len(legs)-row["commission"])-len(legs)
    pnl = payoff(legs, prices, cash)
    short = next((l for l in legs if l["units"] < 0), None)
    touch = recovery = None
    if short:
        call = short["kind"] == "call"
        bound = short["strike"]/spot-1
        hit = np.array([max(0, p["high"]) >= bound if call else min(0, p["low"]) <= bound
                        for p in peers])
        touch = float(hit.mean())
        recovery = float((pnl[hit] > 0).mean()) if hit.any() else None
    iv = min(legs, key=lambda l: abs(l["strike"]-spot))
    gap = iv["iv"]**2*iv["t"]-forecast["variance"]
    worst = tail(pnl, .90)["es"]
    edge = float(pnl.mean())
    flags = []
    if row["failures"]:
        flags.append("desk checks failed")
    if forecast["outside"]:
        flags.append("outside history")
    if edge <= 0 or row["ev"] <= 0:
        flags.append("weak economics")
    if touch is not None and touch >= .5:
        flags.append("frequent strike touch")
    if edge <= row["half"]:
        flags.append("spread cost stress")
    return dict(rank=row["rank"], touch=touch, recovery=recovery, variance_gap=gap,
                es=worst, mean=edge, efficiency=edge/row["risk"], flags=flags,
                status="Wait" if flags else "Shadow review only")


def boosted(x, labels, prior):
    """Eight shrinkage steps on squared error with minimum leaf size eight."""
    train = x[:-1]
    cuts = np.quantile(train, [.2, .4, .6, .8], axis=0)
    masks = (x[:, None, :] <= cuts).reshape(len(x), -1).T
    n = masks[:, :-1].sum(axis=1)
    valid = (n >= 8) & (n <= len(train)-8)
    if not valid.any():
        return float(prior)
    masks, n = masks[valid], n[valid]
    fit = np.full(len(x), prior, dtype=float)
    for _ in range(8):
        residual = labels-fit[:-1]
        left = (masks[:, :-1]*residual).sum(axis=1)
        right = residual.sum()-left
        m = len(train)-n
        best = int(np.argmax(left**2/n + right**2/m))
        fit += .15*np.where(masks[best], left[best]/n[best], right[best]/m[best])
    return float(np.clip(fit[-1], 0, 1))


def extreme(values):
    """95th percentile of absolute remaining returns via excess moments over p80."""
    if len(values) < 100:
        return None
    a = np.abs(np.asarray(values, dtype=float))
    threshold = np.quantile(a,.8)
    excess = a[a>threshold]-threshold
    if len(excess)<20 or not np.isfinite(a).all() or excess.var()<=0:
        return None
    shape = .5*(1-excess.mean()**2/excess.var())
    if not -.5 < shape < .5:
        return None
    scale = excess.mean()*(1-shape)
    ratio = len(excess)/len(a)/.05
    delta = math.expm1(shape*math.log(ratio))/shape if abs(shape)>1e-8 else math.log(ratio)
    return float(threshold+scale*delta)
