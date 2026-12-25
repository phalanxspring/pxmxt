"""Prior completed automatic 0DTE simulations only. No account or broker access."""
from collections import defaultdict
from contextlib import closing
import json
import math
import sqlite3
from statistics import mean, median

from app.analytics.session_paper import ROOTS, STYLES
from app.market_time import exchange_date
from app.services.exit_study import read

GUIDE = (
    " execution_history is prior same-ticker simulated 0DTE fills by strategy, only for "
    "listed ranks if present. Compare otherwise similar opportunities using mean net dollars, "
    "gross wins erased by costs, slippage and entry/exit delay with adverse drift. "
    "Prefer more resilient strategies. Discount fragile margins or skip fragile paper entries. "
    "Positive drift means deterioration, gross at entry and net at exit. Net already includes "
    "drift, commissions and modeled slippage. Never subtract again or modify POP or EV. "
    "Delay bands split at 2 seconds on either side. Association is not causation. "
    "Missing history is neutral. Small, selected samples are uncertain. "
)


def measure(terms,net):
    x=json.loads(terms)
    if any(x.get(k+"_source") not in ("stream","poll") for k in ("entry","exit")):
        return None
    entry,exit_delay=x["entry_delay"],x["exit_delay"]
    slip=round(x["cost"]-1.30*len(x["legs"]),2)
    values=(entry,exit_delay,x["entry_drift"],x["exit_drift"],net,net+x["cost"],slip)
    if not all(math.isfinite(v) for v in values) or min(entry,exit_delay,slip)<0:
        return None
    return values


def profiles(db,symbol,day):
    if symbol not in ROOTS:
        return {}
    rows=db.execute("""SELECT day,style,terms,net FROM trials
        WHERE symbol=? AND closed IS NOT NULL AND reason IS NOT NULL AND reason!='unresolved'
        AND day IN (SELECT DISTINCT day FROM scans WHERE symbol=? AND day<?
                    ORDER BY day DESC LIMIT 20)""",(symbol,symbol,day))
    groups=defaultdict(list)
    dates=defaultdict(set)
    for date,style,terms,net in rows:
        if style not in STYLES:
            continue
        try:
            sample=measure(terms,net)
        except (ArithmeticError,ValueError,KeyError,TypeError,AttributeError):
            continue
        if sample:
            groups[style].append(sample)
            dates[style].add(date)
    result={}
    for style,samples in groups.items():
        if len(samples)<5 or len(dates[style])<3:
            continue
        entry,exit_delay,opening,closing,net,gross,slip=zip(*samples)
        profile=dict(trades=len(samples),sessions=len(dates[style]),
                     median_entry_ms=round(median(entry)*1000),
                     median_exit_ms=round(median(exit_delay)*1000),
                     mean_entry_drift=round(mean(opening),2),mean_exit_drift=round(mean(closing),2),
                     mean_slippage=round(mean(slip),2),mean_gross=round(mean(gross),2),
                     mean_net=round(mean(net),2),
                     wins_erased=sum(g>0>=n for g,n in zip(gross,net)))
        for slow,key in enumerate(("fast","slow")):
            band=[v[4] for v in samples if (max(v[:2])>=2)==slow]
            if band:
                profile[key]=dict(count=len(band),mean_net=round(mean(band),2))
        result[style]=profile
    return result


def discovery(path,symbol,at,details,rows):
    if symbol not in ROOTS or not path.is_file():
        return {}
    day=str(exchange_date(at))
    try:
        with closing(read(path)) as db:
            history=profiles(db,symbol,day)
    except (sqlite3.Error,OSError):
        return {}
    result={}
    for detail,row in zip(details,rows):
        if str(detail.get("expiry"))==day and row.strategy in history:
            result.setdefault(row.strategy,dict(history[row.strategy],ranks=[]))["ranks"].append(row.rank)
    return result
