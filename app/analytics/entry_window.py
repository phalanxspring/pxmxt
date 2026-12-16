"""Flat-spot, constant IV payout sensitivity. No inferred fills or future POP."""
from math import isfinite
import numpy as np
from scipy.special import ndtr

from app.market_calendar import MarketCalendar,get_market_session
from app.market_time import exchange_date


def estimate(legs,plot,spot,kind,units,profit,loss,remaining,floor):
    if profit is None or loss is None or loss<=0 or not isfinite(profit+loss):
        return None
    ratio = profit/loss
    result = dict(ratio=ratio,floor=floor,meets=ratio>=floor,seconds=None,capped=False)
    limit = int(min(remaining,plot["years"]*31536000)) if plot else 0
    if not result["meets"] or limit<=60 or not 0<spot or any(
            not l["iv"] or not 0<l["iv"]<=5 or not 0<l["bid_price"]<=l["ask_price"] for l in legs):
        return result
    # Reprice entry at the original natural sides, holding each initial width constant.
    times = np.arange(0,limit,60)
    years = plot["years"]-times/31536000
    forward = spot*np.exp(-plot["dividend"]*years)
    sign = 1 if kind=="call" else -1
    change = np.zeros_like(years)
    usable = np.ones(len(times),dtype=bool)
    for leg in legs:
        sigma = leg["iv"]*np.sqrt(years)
        strike = leg["strike"]*np.exp(-plot["rate"]*years)
        d2 = np.log(forward/strike)/sigma-sigma/2
        value = sign*(forward*ndtr(sign*(d2+sigma))-strike*ndtr(sign*d2))
        mid = (leg["ask_price"]+leg["bid_price"])/2
        mark = value+(mid-value[0])*years/plot["years"]
        usable &= mark>(leg["ask_price"]-leg["bid_price"])/2
        change += units*leg["side"]*(mark-mid)
    # One dollar of additional entry debit reduces profit and increases loss equally.
    valid = usable & (loss+change>0) & (profit-change>=floor*(loss+change))
    failures = np.flatnonzero(~valid)
    result.update(seconds=int(times[failures[0]]) if len(failures) else limit,capped=not len(failures))
    return result


def attach(details,result,params,requested):
    try:
        percent = float(requested)
    except (ValueError,TypeError):
        percent = 20
    floor = percent/100 if 1<=percent<=1000 else .2
    at = result.evaluated_at
    session = get_market_session(MarketCalendar.NYSE,exchange_date(at))
    if not session or not session.market_open<=at<session.market_close:
        return
    for info,item in zip(details,result.opportunities):
        leg = getattr(item,"opportunity",item)
        if leg is item:
            profit,loss = leg.maximum_profit,leg.maximum_loss
            multiplier = leg.multiplier
        else:
            profit,loss = leg.economics.net_max_profit,leg.economics.net_max_loss
            multiplier = leg.long_quote.contract.multiplier
        kind = "call" if leg.strategy.endswith("call") else "put"
        result_row = estimate(info["legs"],info["plot"],result.underlying_price,kind,
            params.quantity*multiplier,profit,loss,(session.market_close-at).total_seconds(),floor)
        if result_row:
            result_row["distance"] = min(abs(l["strike"]-result.underlying_price) for l in info["legs"])
            info["entry_window"] = result_row
