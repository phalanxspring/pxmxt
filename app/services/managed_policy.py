"""Second-generation managed paper selectors. No broker interface."""
import asyncio
from contextlib import closing
from datetime import date
import logging
import sqlite3
import time

from app.services import ai_research as ai, flow_context, managed_study, session_paper as paper

START = date(2026, 12, 31)
LOG = logging.getLogger(__name__)
COMMON = (
    "Rank independently within each QQQ 0DTE strategy. Choose one local id per strategy "
    "or 0 to abstain. Prefer no trade to weak evidence. Low maintenance, net dollars "
    "before win rate. EV is modeled expiry net, not managed exit expectancy. Cost "
    "already included. Strike offsets are strike minus spot, buy then sell for spreads. IV is implied volatility. Do not invent missing evidence. "
    "Historical results overlap and are uncertain. Never change risk limits. "
)


def shortlist(pool):
    """Three highest net EVs per strategy, breaking ties by lower risk and cost."""
    return {k: sorted(rows, key=lambda x: (-x["ev"], x["risk"], x["cost"], x["legs"]))[:3]
            for k, rows in sorted(pool.items()) if rows}


def movement(root, session, slot, spot):
    from app.services.qqq_profit import spot_at
    from app.services.profit_review import regime
    try:
        with closing(paper.read(root/"samples.sqlite")) as src:
            five, fifteen = [spot_at(src, session, slot-i) for i in (1, 3)]
        return regime(spot, five, fifteen)
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, ArithmeticError, EOFError):
        return "unknown"


def prepare(root, session, slot, menu):
    flat = {f"{k}/{i}": x for k, rows in menu.items() for i, x in enumerate(rows, 1)}
    regime, memory = managed_study.retrieve(root, session, slot, flat)
    market = movement(root, session, slot, next(iter(flat.values()))["spot"])
    metrics = {}
    for k, rows in menu.items():
        metrics[k] = []
        for i, x in enumerate(rows, 1):
            m = {key: x[key] for key in ("ev", "pop", "risk", "gain", "cost", "target", "stop")}
            m.update(id=i, iv=round(sum(x["ivs"])/len(x["ivs"]), 5))
            if "strike_offsets" in x:
                m["strike_offsets"] = x["strike_offsets"]
            profile = memory.get(f"{k}/{i}", {}).get("portfolios", {}).get("primary")
            if profile:
                m["prior_primary"] = profile
            metrics[k].append(m)
    return regime, market, metrics


async def decide(menu, metrics, context, market, regime, history, deadline):
    control = {k: int(rows[0]["ev"] > 0) for k, rows in menu.items()}
    fields = {k: ai.option(list(range(len(rows)+1))) for k, rows in menu.items()}

    async def review(name, guide, **extra):
        try:
            remaining = deadline-time.time()
            if remaining <= 0:
                return {}
            return await asyncio.wait_for(ai.ask("comparison", COMMON+guide,
                dict(strategies=metrics, session_regime=regime, **extra), fields), remaining)
        except Exception as exc:
            LOG.warning("Managed %s review unavailable (%s)", name, type(exc).__name__)
            return {}

    async def challenge():
        if not context or not 0 <= time.time()-context["at"] <= 15:
            return {}
        return await review("challenger", "Stress net profitability against reversals, IV, "
                            "entry and exit drift, latency, and futures changes in basis points. "
                            "Skip fragile edges. Require positive expected net after stress. "
                            +flow_context.GUIDE, movement=market, execution_history=history,
                            qqq_analogues=context)

    primary, challenger = await asyncio.gather(
        review("primary", "Use modeled net EV and qualified prior Primary outcomes. "
               "Require evidence of positive net expectancy after costs. Penalize downside tails. "
               "Execution history is prior operational QQQ by strategy, not an extra fee.",
               execution_history=history),
        challenge())
    return dict(primary=primary, control=control, challenger=challenger)


async def run(root, session, slot, pool, context, history):
    if not pool or not (root/"enabled").is_file() or any(
            (root/f).exists() for f in ("pause-ai", "pause-auto-paper")):
        return
    menu = shortlist(pool)
    regime, market, metrics = await asyncio.to_thread(prepare, root, session, slot, menu)
    deadline = min((slot+1)*300, session.market_close.timestamp()-1200,
                   max(x["oldest"] for rows in menu.values() for x in rows)+12)
    choices = await decide(menu, metrics, context, market, regime, history, deadline)
    await asyncio.to_thread(managed_study.start, root, session, slot,
        {k: rows[0] for k, rows in menu.items()}, (), regime, time.time(), {},
        menu=menu, choices=choices, metrics=metrics)
