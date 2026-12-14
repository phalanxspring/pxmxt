"""Snapshot-bound option liquidity and view-only mark scenarios."""
from collections import defaultdict
from datetime import timedelta
from math import isfinite

from app.analytics.exceptions import FinancialNumericalError
from app.analytics.pricing import black_scholes
from app.analytics.probability import probability_of_profit
from app.expiration_time import resolve_expiration_timing
from app.services.live_analysis import evidence


def _total(quotes, field):
    values = [getattr(q, field) for q in quotes]
    return sum(values) if values and None not in values else None


def _plot(quotes, sides, result, item, params):
    """Entry crosses the spread. Subsequent observations are midpoint marks."""
    at = result.evaluated_at
    timing = resolve_expiration_timing(quotes[0].contract, evaluated_at=at)
    seconds = timing.remaining_seconds
    if seconds <= 0:
        return None
    units = params.quantity * quotes[0].contract.multiplier
    entry = units * sum(s*(q.ask if s>0 else q.bid) for q,s in zip(quotes,sides))
    entry += getattr(item, "opportunity", item).commission_cost
    mark = units * sum(s*(q.ask+q.bid)/2 for q,s in zip(quotes,sides))
    times = [q.quote_timestamp for q in quotes]
    plot = dict(entry=entry, mark=mark, observed=max(times).isoformat(),
                years=timing.time_to_expiry, rate=params.risk_free_rate, dividend=params.dividend_yield,
                expiry=(at+timedelta(seconds=seconds)).isoformat(), curves=[])
    if not all(q.implied_volatility and q.implied_volatility>0 for q in quotes):
        return plot
    for move in (-.05, 0, .05):
        points = []
        for step in range(13):
            fraction = step/12
            spot = result.underlying_price*(1+move*fraction)
            value = 0
            for q,side in zip(quotes,sides):
                c = q.contract
                if step == 12:
                    price = max(0, (spot-c.strike)*(1 if c.option_type=="call" else -1))
                else:
                    price = black_scholes(c.option_type, spot, c.strike,
                        timing.time_to_expiry*(1-fraction), q.implied_volatility,
                        params.risk_free_rate, params.dividend_yield).price
                value += side * price
            points.append(round(units*value-entry, 2))
        if not all(isfinite(x) for x in points):
            return None
        plot["curves"].append(points)
    return plot


def _worthless(quote, result, params):
    """Per-leg risk-neutral probability of zero intrinsic value at expiry."""
    contract = quote.contract
    if not quote.implied_volatility:
        return None
    try:
        timing = resolve_expiration_timing(contract, evaluated_at=result.evaluated_at)
        return probability_of_profit(
            spot=result.underlying_price, breakeven=contract.strike,
            time_to_expiry=timing.time_to_expiry, volatility=quote.implied_volatility,
            direction="below" if contract.option_type == "call" else "above",
            risk_free_rate=params.risk_free_rate, dividend_yield=params.dividend_yield,
        )
    except (ArithmeticError, ValueError):
        return None


def _sensitivities(quote, result, params):
    """Unsigned contract side, per share. Ticket applies position sign and units."""
    if not quote.implied_volatility:
        return None
    c = quote.contract
    try:
        timing = resolve_expiration_timing(c, evaluated_at=result.evaluated_at)
        g = black_scholes(c.option_type, result.underlying_price, c.strike,
                          timing.time_to_expiry, quote.implied_volatility,
                          params.risk_free_rate, params.dividend_yield)
        return dict(delta=g.delta, gamma=g.gamma, theta_day=g.theta/365,
                    vega_point=g.vega/100)
    except (ArithmeticError, ValueError, FinancialNumericalError):
        return None


def describe(chain, result, params):
    quotes = {q.contract.contract_symbol:q for q in chain.contracts}
    by_expiry = defaultdict(list)
    for q in quotes.values():
        by_expiry[q.contract.expiration].append(q)
    details = []
    for row,item in zip(evidence(result),result.opportunities):
        selected = [quotes[name] for name in row.contracts]
        sides = [1,-1] if len(selected)==2 else [-1 if row.strategy.startswith("short_") else 1]
        group = by_expiry[selected[0].contract.expiration]
        legs = []
        for q,side in zip(selected,sides):
            size = q.bid_size+q.ask_size
            legs.append(dict(side=side, strike=q.contract.strike, volume=q.volume,
                bid_price=q.bid, ask_price=q.ask, last=q.last,
                worthless=_worthless(q, result, params), greeks=_sensitivities(q, result, params),
                iv=q.implied_volatility, oi=q.open_interest, bid=q.bid_size, ask=q.ask_size,
                pressure=round(100*(q.bid_size-q.ask_size)/size,1) if size else None))
        totals = {}
        for kind in ("call","put"):
            part = [q for q in group if q.contract.option_type==kind]
            totals[kind] = [_total(part,"volume"), _total(part,"open_interest")]
        try:
            plot = _plot(selected,sides,result,item,params)
        except (ArithmeticError, ValueError):
            plot = None
        details.append(dict(expiry=selected[0].contract.expiration.isoformat(), legs=legs, totals=totals, plot=plot))
    return details


def enrich(details, rows, depth, trades, news):
    """Deduplicate repeated spread legs and expirations for the local model."""
    contracts, groups, links = {}, {}, []
    for detail,row in zip(details,rows):
        group = (detail["expiry"],) + tuple(detail["totals"]["call"]+detail["totals"]["put"])
        groups.setdefault(group,len(groups))
        refs = []
        for name,leg in zip(row.contracts,detail["legs"]):
            leg["depth"] = depth.get(name)
            leg["flow"] = trades.get(name)
            if name not in contracts:
                contracts[name] = [len(contracts)+1,leg["strike"],leg["volume"],leg["oi"],
                                   leg["pressure"],leg["depth"],leg["flow"]]
            refs.append(leg["side"]*contracts[name][0])
        links.append([groups[group],*refs])
    return dict(contracts=list(contracts.values()),expiries=list(groups),legs=links,
                headlines=[x["title"] for x in news])
