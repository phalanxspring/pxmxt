"""Frozen QQQ verticals. All cash amounts are integer cents per spread."""
from datetime import date
from decimal import Decimal
from statistics import median

from app.analytics.futures_replay import candidates
from app.analytics.replay import Forecast, replay
from app.analytics.spreads import STRATEGIES
from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import exchange_date
from app.services.history_options import COSTS
from app.services.opportunity_input import prepare_opportunity_input
from app.services.opportunity_quality import OpportunityMarketDataQualityError
from app.services.paper_returns import expiration_pnl

MINUTES = (15,30,60)
TARGETS = (25,50,75)
RULES = ("hold", "15m","30m","60m","25%","50%","75%")


def opening(at,chain,rows):
    eligible = candidates(rows)
    if not eligible or eligible[0]["strategy"] not in STRATEGIES:
        return None
    row = next(r for r in rows if r["rank"]==eligible[0]["rank"])
    strategy = row["strategy"]
    sides = {l["side"]:l["id"] for l in row["legs"]}
    if len(row["legs"])!=2 or set(sides)!={1,-1}:
        return None
    try:
        book = prepare_opportunity_input(chain,evaluated_at=at).chain
    except OpportunityMarketDataQualityError:
        return None
    quotes = {q.contract.contract_symbol:q for q in book.contracts}
    if len(quotes)!=len(book.contracts) or not set(sides.values())<=quotes.keys():
        return None
    buy,sell = quotes[sides[1]],quotes[sides[-1]]
    a,b = buy.contract,sell.contract
    sign = 1 if strategy.endswith("call") else -1
    if (a.expiration!=b.expiration or a.expiration<exchange_date(at) or
            any(c.underlying_symbol!="QQQ" or c.multiplier!=100 or
                c.option_type!=STRATEGIES[strategy]["option_type"] for c in (a,b))
            or a.strike==b.strike or (a.strike<b.strike)!=strategy.startswith("bull")
            or sign*(chain.underlying_price-b.strike)>0 or min(buy.ask_size,sell.bid_size)<1
            or sell.bid<=COSTS.slippage_per_share_per_side or buy.ask<=0):
        return None
    credit = Decimal(str(sell.bid))-Decimal(str(buy.ask))
    fees = 2*(Decimal(str(COSTS.fee_per_contract_per_side))+100*Decimal(str(COSTS.slippage_per_share_per_side)))
    terms = dict(ticket=dict(strategy=strategy,quantity=1),fill_credit=str(credit),
                 final_quote=dict(long_strike=a.strike,short_strike=b.strike,opening_fees=str(fees)))
    extrema = [int(100*expiration_pnl(terms,Decimal(str(k)))) for k in (a.strike,b.strike)]
    if max(extrema)<=0 or not -50000<=min(extrema)<0:
        return None
    return dict(strategy=strategy,expiry=str(a.expiration),terms=terms,maximum=max(extrema),
                risk=-min(extrema),rank=row["rank"]),dict(strategy=strategy,long_symbol=sides[1],
                short_symbol=sides[-1],quantity=1,entry=at,pop=row["net_pop"],
                expected_net_pnl=row["expected_net_pnl"],regime="QQQ exit replay")


def paths(day,records):
    session = get_market_session(MarketCalendar.NYSE,date.fromisoformat(day))
    slots = {}
    for at,chain,rows in records:
        slot = int(at.timestamp())//300
        if (not session or not session.market_open<=at<session.market_close or
                slot in slots or chain.underlying_symbol!="QQQ"):
            raise ValueError("Invalid research session")
        slots[slot] = at,chain,rows
    cases = []
    attempts = 0
    for slot,(at,chain,rows) in sorted(slots.items()):
        if slot%3:
            continue
        attempts+=1
        entry = opening(at,chain,rows)
        if not entry:
            continue
        case,trade = entry
        marks = []
        for key in range(slot+1,int(session.market_close.timestamp())//300):
            mark = None
            if key in slots:
                later,book,_ = slots[key]
                if abs((later-at).total_seconds()-300*(key-slot))<=30:
                    outcome = replay(Forecast(**trade,exit=later),chain,book,COSTS)
                    if outcome.pnl is not None:
                        mark = round(outcome.pnl*100)
            marks.append(mark)
        cases.append(dict(case,day=day,marks=marks,slot=slot))
    return dict(attempts=attempts,cases=cases)


def policies(case,close,strict=False):
    marks = case["marks"]
    hold = int(100*expiration_pnl(case["terms"],close)) if close is not None else None
    results = {"hold":hold}
    hits = {}
    for minutes in MINUTES:
        i = minutes//5-1
        results[f"{minutes}m"] = marks[i] if i<len(marks) else None
    for target in TARGETS:
        name = f"{target}%"
        # Default is a sampled rule: never interpolate a fill through an archive gap.
        results[name] = hold
        for i,value in enumerate(marks):
            if value is None:
                if strict:
                    results[name] = None
                    break
                continue
            if value*100>=case["maximum"]*target:
                results[name] = value
                hits[name] = (i+1)*5
                break
    return results,hits


def metrics(rows,key):
    values = [r[key] for r,_ in rows if r[key] is not None]
    matched = [(r[key],r["hold"]) for r,_ in rows if r[key] is not None and r["hold"] is not None]
    times = [h[key] for _,h in rows if key in h]
    return dict(rule=key,n=len(values),missing=len(rows)-len(values),
                mean=round(sum(values)/100/len(values),2) if values else None,
                win=sum(v>0 for v in values)/len(values) if values else None,
                worst=min(values)/100 if values else None,
                paired=len(matched),delta=round(sum(x-y for x,y in matched)/100/len(matched),2) if matched else None,
                saved=sum(x>0 and y<=0 for x,y in matched),missed=sum(y>0 and x<=0 for x,y in matched),
                hits=len(times) if key.endswith("%") else None,minutes=median(times) if times else None)


def summarize(cases,prices):
    rows = [policies(c,prices.get(c["expiry"])) for c in cases]
    common = [pair for pair in rows if all(x is not None for x in pair[0].values())]
    peaks = [(max([0]+[x for x in c["marks"] if x is not None]),r["hold"])
             for c,(r,_) in zip(cases,rows) if r["hold"] is not None]
    positive = [(p,h) for p,h in peaks if p>0]
    strict = [policies(c,prices.get(c["expiry"]),True) for c in cases]
    dates = [c["day"] if c["expiry"]==c["day"] else None for c in cases]
    return dict(strict=[metrics(strict,k) for k in RULES if k.endswith("%")],
                gaps=sum(None in c["marks"] for c in cases),walk=walk_forward(dates,rows),
                n=len(rows),days=len({c["day"] for c in cases}),common=len(common),
                profitable_marks=len(positive),lost=sum(h<=0 for _,h in positive),
                retained=round(sum(max(0,min(p,h)) for p,h in positive)/sum(p for p,_ in positive),4)
                if positive else None,
                rules=[metrics(rows,k) for k in RULES],matched=[metrics(common,k) for k in RULES])


def walk_forward(dates,rows):
    """Same-day expiration cases only (caller supplies eligible dates)."""
    from collections import Counter
    chosen = Counter()
    tested = []
    history = []
    for day in sorted({d for d in dates if d}):
        today = [r for d,(r,_) in zip(dates,rows,strict=True) if d==day and
                 all(value is not None for value in r.values())]
        if not today:
            continue
        if len(history)>=5 and sum(map(len,history))>=20:
            def edge(k):
                return sum(sum(r[k]-r["hold"] for r in group)/len(group)
                           for group in history)/len(history)
            # Maximize prior daily average advantage. Prefer hold and then targets in ties.
            best = max(("hold","25%","50%","75%","60m","30m","15m"),key=edge)
            chosen[best]+=1
            tested.extend((r[best],r["hold"]) for r in today)
        history.append(today)
    return dict(days=len(history),tested=len(tested),choices=dict(chosen),
                delta=round(sum(x-y for x,y in tested)/len(tested)/100,2) if tested else None)
