"""Execution sensitivity, separate from confirmed fills and expiration pricing."""
from math import isfinite, sqrt
import numpy as np
from scipy.special import ndtr

from app.market_time import exchange_date
from app.market_calendar import MarketCalendar, get_market_session

DELAYS = (0,5,15,30,60,120,300,900)
STYLES = {"Low maintenance":120,"Expiration income":300,"Balanced":60,
          "Active management":30,"Momentum":15,"Scalping":5}
STEP = 5
YEAR = 365*86400


def summarize(pnl,entry,target,risk,delay):
    """Signal once at first target or stop. Force a timed exit on paths with no signal."""
    n,last = len(pnl),pnl.shape[1]-1
    index = np.arange(n)
    hit = pnl>=target
    stop = pnl<=-risk*.5
    triggered = (hit|stop).any(axis=1)
    first = np.where(triggered,(hit|stop).argmax(axis=1),last)
    won = hit[index,first]
    captures = int(won.sum())
    offsets = np.arange(last+1)[None,:]-first[:,None]
    broken = (offsets>0)&~hit
    end = np.where(broken.any(axis=1),broken.argmax(axis=1),last)
    duration = (end-first)*STEP
    surrender = (won & ((offsets>0)&(pnl<0)).any(axis=1)).sum()
    rows = []
    for seconds in DELAYS:
        lag = seconds//STEP
        if lag>=last:
            continue
        allowed = entry[:,lag]<=.005
        due = first+lag
        realized = pnl[index,np.minimum(due,last)]
        captured = won & (due<=last) & (realized>=target)
        rows.append(dict(seconds=seconds,entry=float(allowed.mean()),
                         capture=float(captured.mean()),profit=float((realized>0).mean()),
                         ev=float(realized.mean()),late=float((triggered & (due>last)).mean())))
    selected = next((x for x in rows if x["seconds"]==delay),None)
    return dict(target_hit=captures/n,window=float(np.median(duration[won])) if captures else None,
                surrender=float(surrender/captures) if captures else None,delay=delay,
                selected=selected,delays=rows)


def model(spot,legs,years,seconds,fee,quantity,rate,dividend,delay=120,paths=192):
    """Constant-IV, flat-width risk-neutral sensitivity over at most the next 30 minutes."""
    if (not 0<spot<1e6 or not 0<years<=1 or seconds<30 or delay not in DELAYS or
            not 1<=quantity<=100 or len(legs) not in (1,2) or not isfinite(fee) or fee<0):
        return None
    if any(not l["iv"] or not .001<=l["iv"]<=3 or not 0<l["bid_price"]<=l["ask_price"]
           or min(l["bid"],l["ask"])<quantity or l["side"] not in (-1,1)
           or not 0<l["strike"]<1e6 or l["kind"] not in ("call","put") for l in legs):
        return None
    if len(legs)==1 and legs[0]["side"]<0 and legs[0]["kind"]=="call":
        return None
    units = 100*quantity
    cost = sum(l["side"]*(l["ask_price"] if l["side"]>0 else l["bid_price"]) for l in legs)*units
    credit = cost<0
    width = abs(legs[0]["strike"]-legs[-1]["strike"]) if len(legs)==2 else legs[0]["strike"]
    risk = (width*units+cost if credit else cost)+fee
    target = (-cost-fee)*.5 if credit else (cost+fee)*.25
    if min(risk,target)<=0:
        return None
    horizon = int(min(1800,seconds,years*YEAR)//STEP)
    if horizon<6:
        return None
    times = np.arange(horizon+1)*STEP/YEAR
    vol = np.mean([l["iv"] for l in legs])
    rng = np.random.default_rng(160)
    normals = rng.standard_normal((paths,horizon))
    shocks = np.zeros((paths,horizon+1))
    shocks[:,1:] = np.cumsum(normals,axis=1)*sqrt(STEP/YEAR)
    prices = spot*np.exp((rate-dividend-vol**2/2)*times+vol*shocks)
    remaining = np.maximum(years-times,1e-12)
    opening = np.zeros_like(prices)
    closing = np.zeros_like(prices)
    neutral = 0
    for l in legs:
        k,side = l["strike"],l["side"]
        sign = 1 if l["kind"]=="call" else -1
        sigma = l["iv"]*np.sqrt(remaining)
        pv = k*np.exp(-rate*remaining)
        def theoretical(s):
            adjusted = s*np.exp(-dividend*remaining)
            d = np.log(adjusted/pv)/sigma-sigma/2
            return sign*(adjusted*ndtr(sign*(d+sigma))-pv*ndtr(sign*d))
        # Anchor each quote to the current midpoint, decay basis toward intrinsic.
        flat = theoretical(spot)
        basis = ((l["bid_price"]+l["ask_price"])/2-flat[0])*remaining/years
        half = (l["ask_price"]-l["bid_price"])/2
        mark = np.maximum(0,theoretical(prices)+basis)
        opening += side*np.maximum(0,mark+side*half)*units
        closing += side*np.maximum(0,mark-side*half)*units
        neutral += side*max(0,flat[-1]+basis[-1]-side*half)*units
    pnl = closing-cost-2*fee
    result = summarize(pnl,opening-cost,target,risk,delay)
    selected = result["selected"]
    friction = -float(pnl[0,0])/risk
    difficulty = None
    if selected:
        clip = lambda x: max(0.,min(1.,x))
        immediate = result["delays"][0]
        decay = clip((cost+2*fee-neutral)/target)
        erosion = clip((immediate["ev"]-selected["ev"])/target)
        missed = 1-selected["capture"]/result["target_hit"] if result["target_hit"] else 1
        difficulty = round(100*(.15*(1-selected["entry"])+.20*missed+.15*decay+
            .15*clip(friction)+.10*erosion+.10*clip(delay/(result["window"] or STEP))+
            .10*(result["surrender"] if result["surrender"] is not None else .5)+
            .05*clip(900/seconds)))
    return dict(**result,difficulty=difficulty,credit=credit,target=target,seconds=horizon*STEP,
                risk=risk,flat=neutral-cost-2*fee,friction=friction,paths=paths)


def attach(details,result,params,style):
    if result.symbol!="QQQ":
        return
    at = result.evaluated_at
    session = get_market_session(MarketCalendar.NYSE,exchange_date(at))
    if not session or not session.market_open<=at<session.market_close:
        return
    seconds = (session.market_close-at).total_seconds()-300
    from app.services.live_analysis import evidence
    for info,item,row in zip(details,result.opportunities,evidence(result)):
        leg = getattr(item,"opportunity",item)
        if info["expiry"]!=str(session.session_date) or not info["plot"]:
            continue
        quotes = [leg.long_quote,leg.short_quote] if leg is not item else [item]
        if any(getattr(q,"multiplier",100)!=100 or not 0<=(at-q.quote_timestamp).total_seconds()
               <=result.quality.effective_max_quote_age_seconds for q in quotes):
            continue
        kind = "call" if row.strategy.endswith("call") else "put"
        legs = [dict(l,kind=kind) for l in info["legs"]]
        info["management"] = model(result.underlying_price,legs,info["plot"]["years"],seconds,
            leg.commission_cost,params.quantity,params.risk_free_rate,params.dividend_yield,STYLES[style])


def briefing(details,style):
    def brief(m):
        if not m or not m["selected"]:
            return None
        x = m["selected"]
        return [m["difficulty"],round(x["entry"],3),round(x["capture"],3),round(x["ev"],2),
                m["window"],round(m["surrender"],3) if m["surrender"] is not None else None]
    return dict(style=style,delay=STYLES[style],timing=[brief(d.get("management")) for d in details])
