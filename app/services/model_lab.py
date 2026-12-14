"""Read-only research on bounded, validated local QQQ snapshots."""
import asyncio
from contextlib import closing
from datetime import datetime, timedelta
import gzip
import json
from math import log
import os
import sqlite3

import numpy as np

from app.analytics.exit_paths import simulate
from app.analytics.research_models import realized, surface, weights
from app.data.options import OptionChain
from app.market_calendar import MarketCalendar, get_market_session
from app.services import live_analysis

KEYS = ("bs","crr","midpoint")


def accumulate(prior, at, market, spot, checks):
    """Carry up to 120 daily summaries, freezing ensemble weights before each session."""
    daily = list(prior.get("daily",[]))[-119:]
    opened = market.market_open
    day = market.session_date
    old = prior.get("today")
    if old and old["date"]==str(day):
        current = dict(old)
        current["errors"] = list(old["errors"])
        current["test"] = list(old["test"])
        elapsed = (at-datetime.fromisoformat(prior["at"])).total_seconds()
        if 270<=elapsed<=330:
            current["rv"] += log(spot/old["spot"])**2
        else:
            current["complete"] = False
    else:
        if old:
            daily.append(old)
        current = dict(date=str(day),rv=0.,complete=0<=(at-opened).total_seconds()<75,
                       errors=[0.]*3,count=0,weights=weights(daily[-60:]),
                       test=[0.]*4,held=0)
    current["spot"] = spot
    current["through_close"] = 225 <= (market.market_close-at).total_seconds() <= 300
    for error in checks:
        current["count"] += 1
        for i,key in enumerate(KEYS):
            current["errors"][i] += error[key]
        if "blend" in error:
            current["held"] += 1
            for i,key in enumerate((*KEYS,"blend")):
                current["test"][i] += error[key]
    return dict(today=current,daily=daily)


def history(data):
    daily = data.get("daily",[])
    current = data.get("today",{})
    if not current:
        return dict(volatility=realized([]),weights=None,held=0,mae=None)
    day = datetime.fromisoformat(current["date"]).date()
    valid = []
    for obs in reversed(daily):
        for _ in range(14):
            day -= timedelta(days=1)
            if get_market_session(MarketCalendar.NYSE,day):
                break
        if str(day)!=obs["date"] or not obs["complete"] or not obs["through_close"]:
            break
        valid.append(obs)
    held = sum(d["held"] for d in daily+[current])
    return dict(volatility=realized(valid[::-1]),weights=current["weights"],held=held,
                mae=[sum(d["test"][i] for d in daily+[current])/held for i in range(4)] if held else None)


def report(root, rank, target, stop, event, slot=None):
    path = root/"samples.sqlite"
    if not path.is_file():
        return {"state":"waiting"}
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=1)) as db:
        record = db.execute("""SELECT slot,payload FROM samples WHERE payload IS NOT NULL
            AND (? IS NULL OR slot=?) ORDER BY slot DESC LIMIT 1""",(slot,slot)).fetchone()
        recent = db.execute("""SELECT slot,attempted,forecasts FROM samples
            WHERE payload IS NOT NULL ORDER BY slot DESC LIMIT 78""").fetchall()
    if not record:
        return {"state":"waiting"}
    data = json.loads(gzip.decompress(record[1]))
    at = datetime.fromisoformat(data["at"])
    chain = OptionChain.model_validate(data["chain"])
    if chain.underlying_symbol!="QQQ" or int(at.timestamp())//300!=record[0]:
        raise ValueError("Invalid archive")
    policy = data["policy"]
    output = dict(state="archived",recent=recent,at=data["at"],slot=record[0],spot=chain.underlying_price,
                  history=history(data),surface=surface(chain,at,policy["risk_free_rate"]-policy["dividend_yield"]),
                  rows=[dict(rank=row["rank"],strategy=row["strategy"],contracts=row["contracts"])
                        for row in data["forecasts"]])
    chosen = next((row for row in data["forecasts"] if row["rank"]==rank),None)
    if not chosen:
        return output
    weights_today = output["history"]["weights"]
    output["prices"] = []
    for name in chosen["contracts"]:
        values = data["checks"].get(name)
        if values:
            blend = (sum(weights_today[i]*values[key] for i,key in enumerate(KEYS))
                     if weights_today else None)
            output["prices"].append(dict(contract=name,blend=blend,**values))
    output.update(rank=rank,net_pop=chosen["net_pop"],scan_ev=chosen["expected_net_pnl"])
    try:
        with np.errstate(over="raise",invalid="raise",divide="raise"):
            study = simulate(chain,chosen,at,policy,target,stop,event)
        json.dumps(study,allow_nan=False)
        output["study"] = study
    except (ArithmeticError,ValueError):
        output["study"] = None
    return output


async def focus(report):
    """Only accept a metric ID. Python computes and presents the comparison."""
    host = os.getenv("DASHBOARD_QWEN_HOST")
    if not host or not report.get("study") or not live_analysis._capacity.acquire(blocking=False):
        return None
    try:
        options = ["pop","managed","downside","stop"]
        if report["study"]["target"] is not None:
            options.append("target")
        schema = dict(type="object",additionalProperties=False,required=["metric"],
                      properties=dict(metric=dict(type="string",enum=options)))
        request = dict(model=live_analysis.MODEL,temperature=0,max_tokens=40,
            response_format=dict(type="json_schema",json_schema=dict(name="stress",strict=True,schema=schema)),
            messages=[dict(role="system",content="Compare archived risk-neutral stresses. Choose the metric that best explains model disagreement. pop is expiry profit probability, managed is average managed P/L, downside is 5th percentile worst mark, stop and target are first-hit rates. JSON only. /no_think"),
                      dict(role="user",content=json.dumps(report["study"]["scenarios"],allow_nan=False))])
        raw = await asyncio.wait_for(live_analysis._completion(f"http://{host}:1234/v1",request),6)
        answer = json.loads(raw)
        if isinstance(answer,dict) and set(answer)=={"metric"} and answer["metric"] in options:
            return answer["metric"]
    except Exception:
        return None
    finally:
        live_analysis._capacity.release()
