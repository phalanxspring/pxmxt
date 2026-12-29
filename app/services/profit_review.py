"""Prospective QQQ research. Only the isolated review ledger is writable."""
import asyncio
from contextlib import closing
import json
import math
import os
import sqlite3
import time

from app.services import ai_research as ai, flow_pairs, session_paper as paper

FILE = "qqq-profit-review-v1.sqlite"
BULL = {"bull_call", "bull_put", "long_call", "short_put"}
BEAR = {"bear_call", "bear_put", "long_put", "short_call"}


def side(style):
    return 1 if style in BULL else -1 if style in BEAR else 0


def regime(spot, five, fifteen):
    if not all(v and math.isfinite(v) and v > 0 for v in (spot, five, fifteen)):
        return "unknown"
    recent, earlier = spot / five - 1, five / fifteen - 1
    if recent * earlier < 0 and abs(recent) >= .0015 and abs(earlier) >= .0015:
        return "reversal"
    if abs(spot / fifteen - 1) >= .003:
        return "rising" if spot > fifteen else "falling"
    return "muted"


def economics(style, signal, profile, market, occupied):
    # EV and target are net. An eligible prior mean gets half weight at 20 closes.
    n = profile.get("trades", 0)
    ev = signal["ev"]
    score = round((20 * ev + n * profile.get("mean_net", 0)) / (20 + n), 2)
    direction = side(style)
    reasons = []
    if not direction or direction in occupied:
        reasons.append("overlap")
    if market in ("unknown", "reversal") or (direction, market) in ((1,"falling"),(-1,"rising")):
        reasons.append("regime")
    if signal["target"] < max(15, 2 * signal["cost"]):
        reasons.append("payout")
    if score <= 0 or not math.isfinite(score):
        reasons.append("expectancy")
    return dict(net_score=score, modeled_ev=ev, prior_mean=profile.get("mean_net"),
                prior_closes=n, target=signal["target"], risk=signal["risk"],
                cost=signal["cost"], regime=market, blocked=reasons)


def prepare(root, session, slot, best, history):
    from app.services.qqq_profit import spot_at
    with closing(paper.read(root/"samples.sqlite")) as src:
        prices = [spot_at(src, session, slot-i) for i in (1,3)]
    with closing(paper.read(root/paper.FILE)) as db:
        # Freeze exposure before this slot's original decisions, including pending signals.
        occupied = {side(style) for style, in db.execute("""
            SELECT style FROM trials WHERE day=? AND symbol='QQQ' AND slot<?
            AND entered<? AND (closed IS NULL OR closed>=?)
            UNION SELECT style FROM signals WHERE day=? AND symbol='QQQ' AND slot<?
            AND state='pending'""", (str(session.session_date),slot,slot*300,slot*300,
                                     str(session.session_date),slot))}
    return {k:economics(k,x,history.get(k,{}),regime(x["spot"],*prices),occupied)
            for k,x in best.items()}


def save(root, day, slot, evidence, result):
    path = root/FILE
    os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS reviews(
            slot INTEGER PRIMARY KEY, day TEXT, evidence TEXT, result TEXT)""")
        db.execute("INSERT OR IGNORE INTO reviews VALUES(?,?,?,?)",
                   (slot,day,json.dumps(evidence,allow_nan=False),json.dumps(result)))


async def review(root, session, slot, best, history):
    def allowed():
        return (time.time() < min((slot+1)*300,session.market_close.timestamp()-1200)
                and (root/"enabled").is_file() and not (root/"pause-ai").exists()
                and not (root/"pause-auto-paper").exists())
    if not allowed():
        return
    evidence = await asyncio.to_thread(prepare,root,session,slot,best,history)
    ranks = sorted((k for k,x in evidence.items() if not x["blocked"]),
                   key=lambda k:(-evidence[k]["net_score"], k))
    if not allowed():
        return
    result = dict(pick=None,reason="unavailable")
    if evidence:
        try:
            result = await ai.ask("comparison",
                "Low maintenance QQQ research only. Choose at most one candidate or skip all. "
                "Prefer higher positive expected net dollars over win rate. Scores blend modeled "
                "net EV and prior net dollars. Costs already included. Skip weak or fragile "
                "advantages. Blocked candidates are ineligible. If no choices remain, "
                "return skip and identify the main reason. Never authorize trading.",
                dict(ranked=[dict(strategy=k,**evidence[k]) for k in ranks],
                     excluded={k:v["blocked"] for k,v in evidence.items() if v["blocked"]}),
                dict(pick=ai.option(["skip",*ranks]),
                     reason=ai.option(["expectancy","cost","risk","regime","overlap","uncertain"])))
            if not allowed():
                result = dict(pick=None,reason="late")
        except Exception:
            result = dict(pick=None,reason="unavailable")
    result.update(forced=not ranks,model=ai.model_for("comparison"))
    await asyncio.to_thread(save,root,str(session.session_date),slot,evidence,result)


def results(root, day):
    if not (root/FILE).is_file() or not (root/flow_pairs.FILE).is_file():
        return []
    rows = []
    with closing(paper.read(root/FILE)) as db, closing(paper.read(root/flow_pairs.FILE)) as pairs:
        for slot, raw, decision in db.execute(
                "SELECT slot,evidence,result FROM reviews WHERE day=? ORDER BY slot DESC",(str(day),)):
            evidence, result = json.loads(raw), json.loads(decision)
            pick = result["pick"]
            row = pairs.execute("SELECT scored FROM pairs WHERE day=? AND slot=?",
                                (str(day),slot)).fetchone()
            scores = json.loads(row[0]) if row and row[0] else {}
            eligible = sorted(evidence,key=lambda k:(-evidence[k]["net_score"], k))
            complete = bool(pick and evidence) and all(
                k in scores and len(scores[k])==4 and scores[k][3] is not None for k in evidence)
            rows.append(dict(slot=slot,**result,ranking=[dict(style=k,**evidence[k]) for k in eligible],
                             net=(0 if pick=="skip" else scores[pick][0]) if complete else None,
                             primary=round(sum(scores[k][0] for k in evidence if scores[k][2]),2)
                             if complete else None))
    return rows
