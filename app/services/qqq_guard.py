"""Advisory checks. Local snapshots only, no broker calls or trading authority."""
from collections import defaultdict
from contextlib import closing
from functools import lru_cache
import json
import sqlite3

from app.market_time import exchange_date
from app.services import pop_history

ERRORS = (OSError, sqlite3.Error, ValueError, TypeError, KeyError, ArithmeticError)


def reader(path):
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=.15)


@lru_cache(maxsize=4)
def history(root, day, version):
    """First observation per session, contract set and strategy/POP decile."""
    groups = defaultdict(list)
    seen = set()
    with closing(reader(root/"shadow-v1.sqlite")) as frames, closing(reader(root/pop_history.FILE)) as db:
        marks = {slot-1:json.loads(m) for slot,m in frames.execute(
            """SELECT slot,json_extract(data,'$.marks') FROM frames WHERE day<?
               ORDER BY slot DESC LIMIT 4680""",(day,)) if m}
        for d,slot,rank,bucket,identity,y in db.execute(
                """SELECT day,slot,rank,bucket,identity,y FROM outcomes
                   WHERE day<? ORDER BY day DESC,slot,rank LIMIT 117000""",(day,)):
            key = d, bucket, identity
            if key in seen or y not in (0,1):
                continue
            seen.add(key)
            mark = marks.get(slot,{}).get(str(rank))
            groups[bucket].append((d,y,mark is not None and mark>0))
    result = {}
    for key, rows in groups.items():
        profits = [(d,y) for d,y,positive in rows if positive]
        qualified = len({d for d,_ in profits}) >= 20 and len(profits)>=30
        result[key] = dict(days=len({d for d,_,_ in rows}), n=len(rows),
                           failed=sum(1-y for _,y,_ in rows), profitable=len(profits),
                           retained=sum(y for _,y in profits),
                           rate=round(sum(y for _,y in profits)/len(profits),3) if qualified else None)
    return result


def inputs(root, day, now):
    path = root/"shadow-v1.sqlite"
    try:
        with closing(reader(path)) as db:
            points = db.execute("""SELECT json_extract(data,'$.at'),json_extract(data,'$.spot')
                FROM frames WHERE day=? AND slot BETWEEN ? AND ? ORDER BY slot DESC""",
                (day,int(now//300)-3,int(now//300))).fetchall()
        points = [(t,p) for t,p in points if 150<=now-t<=900 and p>0]
    except ERRORS:
        points = []
    try:
        stats = history(root,day,tuple(p.stat().st_mtime_ns for p in (path,root/pop_history.FILE)))
    except ERRORS:
        stats = {}
    return points, stats


def measure(points, now, spot, direction, strike, stability, stats):
    # Positive velocity means motion adverse to the strategy, even past the boundary.
    speed = gap = turn = None
    if direction:
        if strike is not None:
            gap = round(direction*(strike-spot),3)
        if points and 150<=now-points[0][0]<=450:
            t, last = points[0]
            speed = round(direction*(spot-last)*60/(now-t),3)
            if len(points)>1 and 270<=t-points[1][0]<=330:
                older = points[1][1]
                turn = direction*(last-older)/older <= -.001 and direction*(spot-last)/last >= .001
    falling = bool(stability and stability.get("drop"))
    flags = []
    if falling:
        flags.append("rapid POP decline")
    if gap is not None and gap<=0:
        flags.append("strike reached")
    if turn:
        flags.append("adverse reversal")
    return dict(gap=gap, speed=speed, reversal=turn, drop=falling if stability else None,
                slope=stability.get("slope") if stability else None, history=stats, flags=flags)


def attach(root, at, spot, entries):
    day = str(exchange_date(at))
    points, stats = inputs(root,day,at.timestamp())
    for dest,strategy,p,legs in entries:
        short = [x for x in legs if x.get("side",x.get("units",0))<0]
        side = {"bear_call":1,"short_call":1,"bull_put":-1,"short_put":-1,
                "long_put":1,"bear_put":1,"long_call":-1,"bull_call":-1}.get(strategy)
        # The short leg of a debit vertical caps upside. Crossing it is favorable.
        exposed = strategy in ("bear_call","bull_put","short_put","short_call")
        match = stats.get(pop_history.bucket(strategy,p)) if dest["expiry"]==day else None
        dest["guard"] = measure(points,at.timestamp(),spot,side,
                                short[0]["strike"] if exposed and len(short)==1 else None,dest.get("stability"),match)


def brief(g):
    h = g["history"] or {}
    failure = round(h["failed"]/h["n"],3) if h.get("days",0)>=20 and h["n"]>=30 else None
    return [g["gap"],g["speed"],g["reversal"],g["drop"],h.get("rate"),failure]


def decision(rows, checks, rank, support):
    """Withhold weak preferences. Keep original numeric evidence and ranks intact."""
    if len(rows)!=len(checks) or not 1<=rank<=len(rows):
        return "incomplete checks"
    if rows[rank-1].expected_net_pnl <= 0:
        return "nonpositive modeled net expectancy"
    gap, _, turn, drop, _, _ = checks[rank-1]
    if drop:
        return "rapid POP decline"
    if gap is not None and gap<=0:
        return "short strike reached"
    if turn:
        return "adverse reversal"
    if support<2:
        return "Qwen abstained" if not support else "weak Qwen support"
    return None
