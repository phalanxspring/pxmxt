"""Prospective, read-only QQQ candidate comparisons. Never authorizes execution."""
import asyncio
from contextlib import closing
from datetime import datetime, timezone
import json
import logging
from math import isfinite
import os
import shutil
import sqlite3
from statistics import mean

import numpy as np

from app.analytics import management
from app.services import pop_history
from app.analytics import desk_models as models
from app.analytics.exit_paths import simulate
from app.analytics.research_models import surface
from app.data.options import OptionChain
from app.expiration_time import resolve_expiration_timing
from app.market_calendar import MarketCalendar, get_market_session
from app.market_time import exchange_date
from app.services import ai_research as ai, desk_evidence as evidence, option_depth, strike_desk
from app.services.operations import reader,encode
from app.services.qqq_research import ROOT,PERIOD,RESERVE

FILE = "decisions-v1.sqlite"
LOG = logging.getLogger(__name__)


def ledger(root):
    path = root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    db = sqlite3.connect(path,timeout=2)
    db.execute("""CREATE TABLE IF NOT EXISTS studies(slot INTEGER PRIMARY KEY,day TEXT,
        body TEXT,review TEXT,close REAL)""")
    return db


def sync(db,root,now):
    if not (root/strike_desk.FILE).exists():
        return
    with closing(reader(root/strike_desk.FILE)) as src:
        closes = src.execute("SELECT price,day FROM closes WHERE received<=? ORDER BY day DESC LIMIT 35",
                             (now,)).fetchall()
    with db:
        db.executemany("UPDATE studies SET close=? WHERE day=? AND close IS NULL",closes)


def leg_info(q,at,spot,curve,default,fitted):
    c = q.contract
    timing = resolve_expiration_timing(c,evaluated_at=at)
    t = timing.time_to_expiry
    if not (c.underlying_symbol=="QQQ" and c.multiplier==100 and 0<t<=.18 and
            q.implied_volatility and 0<q.implied_volatility<=3 and 0<q.bid<=q.ask and
            0<=(at-q.quote_timestamp).total_seconds()<=120):
        raise ValueError("Incomplete contract")
    rate,payments = evidence.terms(curve,t,default)
    fit = fitted.get((str(c.expiration),c.strike))
    vol = fit or q.implied_volatility
    args = c.option_type,spot,c.strike,t,vol,rate
    value = models.lattice(*args,payments)
    check = models.lattice(*args,payments,steps=64)
    intrinsic = max(0,(spot-c.strike)*(1 if c.option_type=="call" else -1))
    mid = (q.bid+q.ask)/2
    return dict(symbol=c.contract_symbol,strike=c.strike,kind=c.option_type,t=t,rate=rate,iv=vol,
                expiry=str(c.expiration),mark=mid,value=value,gap=abs(value-check),
                greeks=models.sensitivities(*args),fit=fit,residual=q.implied_volatility-vol if fit else None,
                assignment=bool(payments and c.option_type=="call" and intrinsic>0
                                and mid-intrinsic<=min(payments)[1]),
                width=q.ask-q.bid,size=min(q.bid_size,q.ask_size),oi=q.open_interest,volume=q.volume)


def analyze(row,legs,spot,slot,calibration,flow,context,execution):
    expiry = legs[0]["expiry"]
    if (any(l["expiry"]!=expiry for l in legs) or row["maximum_loss"]<=0
            or len(legs) not in (1,2) or row["strategy"]=="short_call"):
        raise ValueError("Invalid spread or unlimited risk")
    risk = row["maximum_loss"]
    cash = -sum(x["entry"]*x["side"]*100 for x in row["legs"])-row["commission"]
    market = models.paths(spot,legs[0]["t"],mean(l["iv"] for l in legs),legs[0]["rate"],slot)
    scenarios = {}
    for name,prices in market.items():
        pnl = models.payoff(legs,prices,cash)
        scenarios[name] = dict(pop=float(np.mean(pnl>0)),ev=float(pnl.mean()),
                               **models.tail(pnl))
    raw = mean(x["pop"] for x in scenarios.values())
    gap = max(x["pop"] for x in scenarios.values())-min(x["pop"] for x in scenarios.values())
    ev = mean(x["ev"] for x in scenarios.values())
    es = max(x["es"] for x in scenarios.values())
    size = min(l["size"] for l in legs)
    friction = sum(l["width"]*50 for l in legs)
    liq = min(1,size/5)*max(0,1-friction/risk)
    pop = raw
    prior = None
    if expiry==context["day"]:
        prior = calibration.get(evidence.bucket(dict(strategy=row["strategy"],raw=raw)))
        if prior and prior["days"]>=20:
            w = min(.75,prior["days"]/(prior["days"]+40))
            pop = (1-w)*raw+w*prior["rate"]
    matched = context["matches"].get(row["rank"])
    failures = []
    if not context.get("hmm"):
        failures.append("regime unavailable")
    if not prior or prior["days"]<20:
        failures.append("insufficient settled sessions")
    if not size or any(not l["volume"] or not l["oi"] for l in legs):
        failures.append("thin or missing liquidity")
    if any(l["fit"] is None for l in legs):
        failures.append("surface unavailable")
    if any(l["gap"]>.05 for l in legs):
        failures.append("tree disagreement")
    if any(l["assignment"] and l["units"]<0 for l in legs):
        failures.append("dividend exercise risk")
    if not context["curve"]:
        failures.append("carry unavailable")
    if gap>.1:
        failures.append("probability disagreement")
    if not all(flow.get(l["symbol"]) for l in legs):
        failures.append("signed flow unavailable")
    if ev<=0:
        failures.append("nonpositive expectancy")
    rate = execution.get("rates",{}).get("60")
    cost = execution.get("slippage")
    adjusted = rate["rate"]*(ev-cost) if rate and cost is not None else None
    if adjusted is None or adjusted<=0:
        failures.append("unverified or negative fill economics")
    if not matched or matched["coverage"]<.8 or matched["days"]<20:
        failures.append("insufficient comparable marks")
    greek = {k:sum(l["units"]*l["greeks"][k] for l in legs) for k in legs[0]["greeks"]}
    return dict(rank=row["rank"],strategy=row["strategy"],expiry=expiry,legs=legs,risk=risk,
                cash=cash,commission=row["commission"],greeks=greek,raw=raw,pop=pop,ev=ev,gap=gap,es=es,matched=matched,
                scenarios=scenarios,adjusted=adjusted,prior=prior,failures=failures,half=friction,
                flow=[flow.get(l["symbol"]) for l in legs],size=size,
                relative=cash+sum(l["units"]*l["value"] for l in legs),
                score=models.evidence_score(pop,ev if adjusted is None else adjusted,risk,es,liq,gap))


def build(db,root,sample,slot,now):
    at = datetime.fromisoformat(sample["at"])
    chain = OptionChain.model_validate(sample["chain"])
    day = str(exchange_date(at))
    if chain.underlying_symbol!="QQQ" or not 0<=(now-at).total_seconds()<=180:
        raise ValueError("Invalid observation")
    context = evidence.history(root,sample,slot)
    for key in ("index_futures","session_risk","order_flow"):
        if sample.get(key):
            context[key] = sample[key]
    context["breadth"],_ = evidence.peers(root,slot,now.timestamp())
    curve = evidence.carry(root,at)
    context["expanded"] = evidence.expanded(root,at)
    context.update(day=day,curve=curve and curve["as_of"])
    policy = sample["policy"]
    surfaces = surface(chain,at,policy["risk_free_rate"]-policy["dividend_yield"])
    fitted = {(s["expiry"],p["strike"]):p["fitted"] for s in surfaces for p in s["points"]}
    term = [dict(expiry=s["expiry"],rmse=s["rmse"],count=len(s["points"]),
                 skew=s["points"][-1]["fitted"]-s["points"][0]["fitted"]) for s in surfaces]
    quotes = {q.contract.contract_symbol:q for q in chain.contracts}
    try:
        flow = option_depth.signed_trades(quotes,at)
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        flow = {}
    imported = evidence.local_file(root,"qqq-executions.json",2000000) or []
    fills = evidence.executions(imported,at.timestamp())
    calibration = evidence.calibration(db,day)
    rows,cache = [],{}
    for row in sample["forecasts"][:25]:
        try:
            legs = []
            for x in row["legs"]:
                name = x["id"]
                if name not in cache:
                    cache[name] = leg_info(quotes[name],at,chain.underlying_price,curve,
                                           policy["risk_free_rate"],fitted)
                legs.append(dict(cache[name],units=100*x["side"]))
            candidate = analyze(row,legs,chain.underlying_price,slot,calibration,flow,context,
                                fills.get(row["strategy"],{}))
            if candidate["expiry"]==day:
                inputs = [dict(kind=l["kind"],iv=l["iv"],strike=l["strike"],side=x["side"],
                               bid=q.bid_size,ask=q.ask_size,bid_price=q.bid,ask_price=q.ask)
                          for l,x in zip(legs,row["legs"]) for q in [quotes[x["id"]]]]
                seconds = (get_market_session(MarketCalendar.NYSE,exchange_date(at)).market_close-at).total_seconds()
                timing = management.model(chain.underlying_price,inputs,legs[0]["t"],seconds-300,
                                          row["commission"],1,legs[0]["rate"],policy["dividend_yield"])
                candidate["management"] = timing
                if not timing or not timing["selected"]:
                    candidate["failures"].append("timing unavailable")
                elif timing["selected"]["ev"]<=0:
                    candidate["failures"].append("nonpositive timed exit scenario")
            rows.append(candidate)
        except (ValueError,KeyError,ArithmeticError):
            continue
    try:
        pop_history.scheduled(root,at,sample,rows)
    except (OSError,sqlite3.Error,ValueError,KeyError,TypeError,ArithmeticError) as exc:
        LOG.warning("Probability history unavailable (%s)",type(exc).__name__)
    from app.services import qqq_guard, news_intel
    news = news_intel.brief(root,at.timestamp())
    if news:
        context["public_news"] = news_intel.prompt(news)
        for candidate in rows:
            candidate["news_risk"] = news_intel.exposure(news,candidate["strategy"])
    try:
        pop = {r["rank"]:r["net_pop"] for r in sample["forecasts"]}
        qqq_guard.attach(root,at,chain.underlying_price,
            [(r,r["strategy"],pop[r["rank"]],r["legs"]) for r in rows])
        for r in rows:
            r["failures"].extend(r["guard"]["flags"])
    except qqq_guard.ERRORS:
        for r in rows:
            r["failures"].append("risk checks unavailable")
    rows.sort(key=lambda r:(-r["score"],r["rank"]))
    exits = None
    if rows:
        first = next(r for r in sample["forecasts"] if r["rank"]==rows[0]["rank"])
        try:
            exits = simulate(chain,first,at,policy,50,50,False,paths=2048)
            exits["alternatives"] = []
            for target,stop in ((25,25),(75,50),(50,75)):
                study = simulate(chain,first,at,policy,target,stop,False,paths=2048)
                values = list(study["scenarios"].values())
                exits["alternatives"].append(dict(target=target,stop=stop,
                    mean=mean(v["managed"] for v in values),worst=min(v["downside"] for v in values)))
        except (ValueError,ArithmeticError):
            pass
    from app.services import qqq_lab
    lab = qqq_lab.attach(root,at,chain.underlying_price,rows,context)
    if lab:
        context["lab"] = lab
    context.pop("matches")
    return dict(at=sample["at"],day=day,spot=chain.underlying_price,context=context,rows=rows,
                terms=term,execution=fills,exits=exits,skipped=len(sample["forecasts"])-len(rows),
                until=min(datetime.fromisoformat(sample["spot_time"]).timestamp()+360,
                          get_market_session(MarketCalendar.NYSE,exchange_date(at)).market_close.timestamp()))


def committee_inputs(body):
    inputs = [{key:r[key] for key in ("rank","strategy","pop","gap","ev","risk","es","size","failures")}
              for r in body["rows"]]
    for entry,r in zip(inputs,body["rows"]):
        if r.get("stability"):
            entry["stability"] = pop_history.brief(r["stability"])
        if r.get("guard"):
            from app.services.qqq_guard import brief
            entry["checks"] = brief(r["guard"])
        m = r.get("management")
        if m and m["selected"]:
            entry["timing"] = [m["difficulty"],round(m["selected"]["capture"],3),round(m["selected"]["ev"],2)]
        entry["failures"] = len(entry["failures"])
    payload = dict(rows=inputs,**({"news":body["context"]["public_news"]} if "public_news" in body["context"] else {}),
                **{key:body["context"][key] for key in ("index_futures","session_risk") if key in body["context"]},
                regime=body["context"]["hmm"],
                         breadth=body["context"]["breadth"],expanded=body["context"]["expanded"])
    lab = body["context"].get("lab")
    if lab:
        f = lab["forecast"]
        audit = dict(adverse=[round(f[k],4) for k in ("base","probability","nonlinear")],
                     watch=[[c["rank"],c["touch"],round(c["es"],2),len(c["flags"])]
                            for c in lab["cases"]])
        if "boosted" in f:
            audit["boosted_adverse"] = round(f["boosted"],4)
            audit["absolute_return_p95"] = f["extreme"]
        if len(encode(dict(payload,lab=audit))) <= 14000:
            payload["lab"] = audit
    flow = body["context"].get("order_flow")
    if flow and len(encode(dict(payload,order_flow=flow)))<=14000:
        payload["order_flow"] = flow
    return payload


async def committee(body):
    return await review_inputs(committee_inputs(body))


async def review_inputs(evidence_only, *, retrospective=False):
    inputs = evidence_only["rows"]
    ids = [0]+[r["rank"] for r in inputs if not r["failures"]]
    prefix = "Retrospective replay. Use only the supplied frozen evidence. " if retrospective else ""
    if "index_futures" in evidence_only or "session_risk" in evidence_only:
        from app.services.index_futures import GUIDE
        prefix += GUIDE
    if "order_flow" in evidence_only:
        from app.services.flow_stream import GUIDE as flow_guide
        prefix += flow_guide
    if "lab" in evidence_only:
        prefix += ("Shadow only. Adverse is half-percent counter-move frequency baseline, "
                   "neighbors and logistic estimate. Watch lists rank, short touch frequency, "
                   "90% loss ES dollars and caution count. Challenge weak evidence, never "
                   "use this experimental panel to promote a candidate. ")
    analyst = await ai.ask("backfill" if retrospective else "desk_analyst",prefix+
        "News bias is positive for bullish headlines, conflict or event window warrants caution. Checks show strike cushion, adverse dollars/min, reversal, rapid POP drop, retention and failure rate. Null is unknown. Compare only zero-failure shadow cases. Prefer low maintenance. Stability gives stable POP, consistency /100, drawdown, pp/min, acceleration, share at .8 or higher, calibrated rate and rapid fall flag. Null is unknown. Respect live declines. Timing is difficulty, target capture and timed EV at 120 seconds, conditional on entry. Select zero if evidence is insufficient. Never recommend execution.",
        evidence_only,dict(rank=ai.option(ids),factor=ai.option(["payoff","liquidity","probability","uncertain"])))
    skeptic = await ai.ask("backfill" if retrospective else "desk_skeptic",prefix+
        "Blindly check timing (difficulty, simulated capture, timed EV) and expiration risks. Identify the strongest reason to reject a comparison and veto one rank, or zero.",
        evidence_only,dict(veto=ai.option([0]+[r["rank"] for r in inputs]),
                           concern=ai.option(["tail","calibration","liquidity","model disagreement","uncertain"])))
    return dict(**analyst,**skeptic,comparison=0 if analyst["rank"]==skeptic["veto"] else analyst["rank"])


def tick(root,now):
    if not (root/"enabled").exists() or not (root/"samples.sqlite").exists() or shutil.disk_usage(root).free<RESERVE:
        return
    with closing(ledger(root)) as db:
        sync(db,root,now.timestamp())
        try:
            pop_history.settle(root,db,str(exchange_date(now)))
        except (OSError,sqlite3.Error,ValueError,KeyError,TypeError,ArithmeticError) as exc:
            LOG.warning("Probability settlement unavailable (%s)",type(exc).__name__)
        slot = int(now.timestamp())//PERIOD
        if now.timestamp()%PERIOD<65 or db.execute("SELECT 1 FROM studies WHERE slot=?",(slot,)).fetchone():
            return
        with closing(reader(root/"samples.sqlite")) as source:
            sample = ai.read_sample(source,slot)
        if not sample or "spot_time" not in sample or not 0<=(now-datetime.fromisoformat(sample["at"])).total_seconds()<=180:
            return
        body = build(db,root,sample,slot,now)
        with db:
            db.execute("INSERT INTO studies(slot,day,body) VALUES(?,?,?)",(slot,body["day"],encode(body)))
        return slot,body


def save(root,slot,review):
    with closing(ledger(root)) as db,db:
        db.execute("UPDATE studies SET review=? WHERE slot=? AND review IS NULL",(encode(review),slot))


async def run(root=ROOT):
    while True:
        try:
            job = await asyncio.to_thread(tick,root,datetime.now(timezone.utc))
            if (job and job[1]["rows"] and os.getenv("DASHBOARD_QWEN_HOST")
                    and not (root/"pause-ai").exists()):
                review = await asyncio.wait_for(committee(job[1]),32)
                if datetime.now(timezone.utc).timestamp()<job[1]["until"] and not (root/"pause-ai").exists():
                    await asyncio.to_thread(save,root,job[0],review)
        except Exception as exc:
            LOG.warning("Decision research unavailable (%s)",type(exc).__name__)
        await asyncio.sleep(30)


def exposure(root,slot,body,watch,now,budget,chosen):
    """Snapshot-only comparison. Never infer that an absent account is flat."""
    if (not watch.get("running") or watch.get("state")!="open" or watch.get("skipped")
            or not 0<=now-watch.get("at",0)<=45 or "rows" not in watch):
        return None
    with closing(reader(root/"samples.sqlite")) as src:
        sample = ai.read_sample(src,slot)
    chain = OptionChain.model_validate(sample["chain"])
    at = datetime.fromisoformat(sample["at"])
    quotes = {q.contract.contract_symbol:q for q in chain.contracts}
    curve = evidence.carry(root,at)
    holdings,alerts = [],[]
    _,peers = evidence.peers(root,slot,now)
    peer_count = 0
    until = min(body["until"],watch["at"]+45)
    for r in watch["rows"]:
        if r["signal"]=="unavailable" or r["until"]<=now:
            return None
        until = min(until,r["until"])
        if r["root"]!="QQQ":
            if (not peers or r["root"] not in peers[0] or r["asset"] not in ("EQUITY","ETF")
                    or not r.get("contract") or not r["contract"]["fresh"]):
                return None
            peer_count += 1
            holdings.append(dict(kind="peer",units=r["quantity"],root=r["root"],
                                 mark=r["contract"]["mark"],greeks={}))
            continue
        if r["asset"] in ("EQUITY","ETF"):
            holdings.append(dict(kind="stock",units=r["quantity"],greeks={"delta":1}))
            continue
        if r["asset"]!="OPTION" or r["multiplier"]!=100 or r["symbol"] not in quotes:
            return None
        leg = leg_info(quotes[r["symbol"]],at,body["spot"],curve,sample["policy"]["risk_free_rate"],{})
        holdings.append(dict(leg,units=100*r["quantity"]))
        if r["metrics"].get("declining") or r["metrics"].get("profit_window"):
            alerts.append(r["signal"])
    trade = [dict(l,mark=x["entry"]) for l,x in zip(chosen["legs"],
             next(r["legs"] for r in sample["forecasts"] if r["rank"]==chosen["rank"]),strict=True)]
    total = {k:sum(l["units"]*l["greeks"].get(k,0) for l in holdings) for k in chosen["greeks"]}
    result = models.portfolio(body["spot"],holdings,trade,slot,budget,peers if peer_count else None,
                              chosen["commission"])
    result["increment_per_risk"] = result["increment"]/chosen["risk"]
    result["peers"] = peer_count
    result["rolls"] = evidence.roll_options(holdings,body["rows"])
    result.update(alerts=alerts,greeks=total,until=until,rank=chosen["rank"])
    return result


def report(root,now,watch,budget,rank):
    from app.services.execution_watch import report as watch_report
    result = dict(state="waiting",execution_allowed=False,decision="No qualifying trade")
    try:
        result["pop_validation"] = pop_history.validation(root)
        result["coverage"] = pop_history.coverage(root,now)
    except (OSError,sqlite3.Error,ValueError):
        result.setdefault("pop_validation",None)
    try:
        result["sampling"] = watch_report(root,now)
    except (ValueError,sqlite3.Error,KeyError):
        result["sampling"] = None
    if not (root/FILE).is_file():
        return result
    with closing(reader(root/FILE)) as db:
        last = db.execute("SELECT slot,body,review,close FROM studies ORDER BY slot DESC LIMIT 1").fetchone()
        if not last:
            return result
        slot,raw,review,close = last
        body = json.loads(raw)
        current = (root/"enabled").is_file() and slot*PERIOD<=now<body["until"]
        result.update(state="shadow" if current else "historical",study=body,
                      review=json.loads(review) if review else None,validation=evidence.validation(db))
        from app.services import qqq_lab
        result["shadow_checks"] = qqq_lab.outcomes(db)
        result["outcomes"] = []
        for raw,d,price in db.execute("""SELECT body,day,close FROM studies WHERE close IS NOT NULL
                                        ORDER BY slot DESC LIMIT 15"""):
            old = json.loads(raw)
            first = next((r for r in old["rows"] if r["expiry"]==d),None)
            if first:
                result["outcomes"].append([old["at"],first["strategy"],first["ev"],
                                           evidence.settlement(first,price)])
    if current and body["rows"]:
        chosen = next((r for r in body["rows"] if r["rank"]==rank),None) if rank else body["rows"][0]
        if chosen:
            try:
                result["portfolio"] = exposure(root,slot,body,watch,now,budget,chosen)
            except (KeyError,ValueError,TypeError,ArithmeticError,sqlite3.Error,OSError):
                result["portfolio"] = None
            if (result["portfolio"] and 1 in result["portfolio"]["within_budget"]
                    and not chosen["failures"] and result["review"]
                    and result["review"]["comparison"]==chosen["rank"]):
                result["decision"] = "Shadow comparison only"
    return result
