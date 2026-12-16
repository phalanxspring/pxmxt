"""Descriptive net expiry POP. No trading or risk decisions."""
from math import exp, log
from statistics import mean, pstdev

WINDOWS = (30,120,300,900)


def summarize(points, seconds, distance, scheduled=False):
    """Ordered distinct observations, epoch seconds and probability fractions."""
    at, live = points[-1]
    gap = 390 if scheduled else 45
    start = len(points)-1
    while start and points[start-1][0]>=at-900 and 0<points[start][0]-points[start-1][0]<=gap:
        start -= 1
    points = points[start:]
    values = [p for _,p in points]
    windows = {}
    for width in WINDOWS:
        segment = [p for t,p in points if t>=at-width]
        if len(segment)>=2 and at-points[0][0]>=width*.8:
            windows[str(width)] = mean(segment)
    ready = len(points)>=3 and at-points[0][0]>=(480 if scheduled else 15)
    sigma = pstdev(values)
    recent = values[-6:]
    move = live-max(recent)
    drop = len(values)>1 and (round(live-values[-2],10)<=-.05 or round(move,10)<=-.08)
    # Compress memory when POP is volatile, near a strike or near expiration.
    base = 450 if scheduled else 75
    half = max(3,min(base/(1+20*pstdev(recent)),seconds/12,base*(.15+distance/.003)))
    avg = values[0]
    slopes = []
    for (t0,p0),(t,p) in zip(points,points[1:]):
        slopes.append(6000*(p-p0)/(t-t0))
        avg = p if abs(p-p0)>=.05 else p+(avg-p)*exp(-log(2)*(t-t0)/half)
    if drop:
        avg = live
    acceleration = None
    if len(slopes)>=2:
        acceleration = 120*(slopes[-1]-slopes[-2])/(at-points[-3][0])
    return dict(live=live,stable=avg if ready else None,windows=windows,points=points,
                sd=sigma if ready else None,score=round(max(0,100-600*sigma)) if ready else None,
                half=round(half,1),drop=drop,delta=move,above=mean(p>=.8 for p in values),
                slope=slopes[-1] if slopes else None,acceleration=acceleration,
                calibrated=None,days=0,gap=None)


def calibrate(days):
    """Day-balanced forward errors. Each day contains (frozen POP, outcome) pairs."""
    prior = []
    improvements = []
    for day in sorted(days):
        pairs = days[day]
        if len(prior)>=20:
            estimate = (sum(prior)+2)/(len(prior)+4)
            improvements.append(mean((p-y)**2-(estimate-y)**2 for p,y in pairs))
        prior.append(mean(y for _,y in pairs))
    gain = mean(improvements) if improvements else None
    passed = len(improvements)>=10 and gain>0
    return dict(days=len(prior),gain=gain,calibrated=(sum(prior)+2)/(len(prior)+4) if passed else None)


def holding(option,spot,mark,avg,size,years):
    from app.analytics.pricing import implied_volatility
    from app.analytics.probability import probability_of_profit
    call = option.option_type=="call"
    strike = float(option.strike)
    iv = implied_volatility(option.option_type,mark,spot,strike,years)
    return probability_of_profit(spot=spot,breakeven=strike+(avg if call else -avg),
        volatility=iv,time_to_expiry=years,direction="above" if call==(size>0) else "below")
