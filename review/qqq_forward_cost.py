"""Completed-session QQQ comparisons. Fixed rules and private aggregate results only."""
from collections import Counter, defaultdict
from contextlib import closing, nullcontext
from datetime import date, datetime, timezone
import json
from math import floor, ceil
import os
from pathlib import Path
from statistics import mean, median
import sys
from tempfile import NamedTemporaryFile

from app.analytics.session_paper import STYLES
from app.services.paper_archive import FILE as ARCHIVE
from review import qqq_edge as edge, qqq_nested as nested, qqq_regime_check as market
from review.package_fills import consume
from review.paper_close import eligible

ARMS = ("QQQ", *edge.ARMS)
VERSION = 1


def sample(root, name, arms, day):
    groups, coverage = edge.load(root,name,arms,day,day)
    if groups is None:
        return {}, [], {}
    entries, cases = {}, []
    with closing(edge.read(root/name)) as db:
        for arm,style,slot,at,terms in db.execute("""SELECT symbol,style,slot,decided,terms
                FROM signals WHERE day=? AND state='entered'""",(str(day),)):
            if arm in arms:
                entries[arm,style,slot] = at,terms
        if name==edge.STUDY and db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cases'").fetchone():
            cases = db.execute("SELECT slot,style,states FROM cases WHERE day=? ORDER BY slot,style",
                               (str(day),)).fetchall()
    verified = {arm:{} for arm in arms}
    for arm in arms:
        for row in groups[arm]:
            style,slot = row["style"],row["slot"]
            try:
                if style not in STYLES:
                    raise ValueError
                at,terms = entries.pop((arm,style,slot))
                obs = nested.observation(row,at,json.loads(terms))
                x = row["x"]
                if not all(edge.finite(x[k]) for k in ("entry_drift","exit_drift")):
                    raise ValueError
                verified[arm][slot,style] = dict(obs,slot=slot,decided=at,row=row)
            except (KeyError, TypeError, ValueError, ArithmeticError):
                coverage[arm]["bad_receipt"] += 1
        coverage[arm]["unmatched_entry"] = sum(k[0]==arm for k in entries)
    return verified,cases,coverage


def aligned(cases, verified, labels):
    """Missing fills, busy, limits, stale decisions and skips are distinct."""
    sets = defaultdict(list)
    excluded = Counter()
    for slot,style,raw in cases:
        states = json.loads(raw)
        choices = {}
        for arm in edge.ARMS:
            action = states.get(arm)
            trade = verified.get(arm,{}).get((slot,style))
            if action=="skip" and trade is None:
                choices[arm] = None
            elif action=="include" and trade is not None:
                choices[arm] = trade
            else:
                excluded[action if action in ("expired","busy","capacity") else "unverified"] += 1
                break
        else:
            legs = {tuple(map(tuple,t["row"]["x"]["legs"])) for t in choices.values() if t}
            if len(legs)>1:
                excluded["identity"] += 1
                continue
            sets["all"].append(choices)
            sets[labels.get(slot,"unknown")].append(choices)
    def scores(rows):
        result = {}
        for arm in edge.ARMS:
            trades = [r[arm] for r in rows if r[arm]]
            net = nested.money(trades)
            stress = nested.money(trades,1)
            differences = sum(bool(r[arm])!=bool(r["control"]) for r in rows)
            result[arm] = dict(entries=len(trades),net=net/100,stress=stress/100,
                               disagreements=differences)
        for item in result.values():
            item["delta"] = round(item["net"]-result["control"]["net"],2)
            item["stress_delta"] = round(item["stress"]-result["control"]["stress"],2)
        return dict(matched=len(rows),arms=result)
    return dict(cases=len(cases),excluded=dict(excluded),groups={k:scores(v) for k,v in sets.items()})


def capture_delta(db, obs, opening):
    """First complete independent one-second snapshot within the known execution window."""
    if db is None:
        return None
    r = obs["row"]
    x = r["x"]
    start = (obs["decided"] if opening else x["trigger"])+.25
    end = r["entered"] if opening else r["closed"]
    recorded = x["cash"]-x["opening_cost"]
    if not opening:
        recorded = r["net"]-recorded
    for second,at,body,missing in db.execute("""SELECT at,captured,body,missing FROM seconds
            WHERE at BETWEEN ? AND ? ORDER BY at""",(floor(start),floor(min(end,start+15)))):
        if not edge.finite(at) or not second<=at<second+1 or at>end:
            continue
        n,flow = consume(x["legs"],(at,json.loads(body),json.loads(missing)),opening,
                         start,end+.000001,1,Counter(),0)
        if n:
            return round(flow-recorded,2)
    return None


def calibrate(rows, db, prediction=None):
    result = {}
    for opening,side in ((True,"entry"),(False,"exit")):
        groups = defaultdict(list)
        for obs in rows:
            x = obs["row"]["x"]
            delay = x[side+"_delay"]
            key = "stream" if x.get(side+"_source")=="stream" else "other"
            bucket = "fast" if delay<=1 else "medium" if delay<=3 else "slow"
            delta = capture_delta(db,obs,opening)
            drag = x[side+"_drift"]/(obs["sides"]/2)
            for k in ("all",key+" "+bucket):
                groups[k].append((delay,drag,delta))
        result[side] = {}
        for k,group in groups.items():
            marked = [d for _,_,d in group if d is not None]
            drifts = sorted(v for _,v,_ in group)
            calibration = None
            if prediction is not None:
                forecast = prediction[side]
                def loss(pred):
                    return mean(max(.75*(x-pred),-.25*(x-pred)) for x in drifts)
                calibration = dict(forecast=forecast, pinball=loss(forecast), zero=loss(0),
                                   exceeded=sum(x>forecast for x in drifts))
            result[side][k] = dict(n=len(group), seconds=median(t for t,_,_ in group),
                drift_per_leg=median(drifts), p75=drifts[ceil(.75*len(drifts))-1],
                p95=drifts[ceil(.95*len(drifts))-1], calibration=calibration,
                observed=len(marked), quote_change=round(sum(marked),2) if marked else None)
    return result


def prior_cost(previous, arm):
    estimates = {}
    for side in ("entry","exit"):
        days = [r.get("portfolios",{}).get(arm,{}) for r in previous]
        points = [p["execution"][side]["all"] for p in days if p.get("complete")]
        if len(points)<5 or sum(p["n"] for p in points)<20:
            return None
        estimates[side] = max(0,median(p["p75"] for p in points))
    return estimates


def policies(rows, labels, estimate):
    if not rows:
        return None
    buffered = nested.select(rows,"cost_buffer",set())
    tagged = [r for r in rows if r["slot"] in labels]
    quiet = [r for r in tagged if labels[r["slot"]].endswith(" / quiet")]
    output = dict(buffer=nested.summarize([(rows,buffered)]),
                  quiet=nested.summarize([(tagged,quiet)]) if tagged else None,
                  unclassified=len(rows)-len(tagged), calibrated=None)
    if estimate is not None:
        retained = [r for r in buffered if r["buffer"]>sum(estimate.values())*100*r["sides"]/2]
        output["calibrated"] = nested.summarize([(rows,retained)])
    return output


def report(root,day,now,previous):
    eligible(day,now)
    if day<date(2026,12,28):
        raise ValueError("outside study")
    labels,market_result = market.study(root,day)
    portfolios,verified,cases = {},{},[]
    archive = (root/ARCHIVE).is_file()
    with (closing(edge.read(root/ARCHIVE)) if archive else nullcontext()) as db:
        for file,arms in ((edge.FILE,("QQQ",)),(edge.STUDY,edge.ARMS)):
            groups,events,counts = sample(root,file,arms,day)
            verified.update(groups)
            cases.extend(events)
            for arm,group in groups.items():
                rows = list(group.values())
                estimate = prior_cost(previous,arm)
                execution = calibrate(rows,db,estimate)
                complete = bool(rows) and len(rows)==counts[arm]["closed"] and not any(
                    n for k,n in counts[arm].items() if k!="closed")
                portfolios[arm] = dict(coverage=dict(counts[arm]),complete=complete,
                    verified=len(rows),execution=execution,forecast_per_leg=estimate,
                    policies=policies(rows,labels,estimate) if complete else None)
    return dict(version=VERSION,created=now.timestamp(),day=str(day),forward=day>=market.START,archive=archive,
                market=market_result,portfolios=portfolios,comparison=aligned(cases,verified,labels))


def run(root,folder,day,now):
    session = eligible(day,now)
    prior = []
    for path in sorted(folder.glob("????-??-??.json")):
        if not str(market.START)<=path.stem<str(day):
            continue
        record = json.loads(path.read_bytes())
        if record["day"]!=path.stem or record["version"]!=VERSION or not record["forward"]:
            raise ValueError("inconsistent prior report")
        if record["created"] < session.market_open.timestamp():
            prior.append(record)
    data = report(root,day,now,prior[-20:])
    data["earlier_reports"] = len(prior[-20:])
    if not data["portfolios"]:
        raise ValueError("missing paper ledgers")
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    raw = json.dumps(data,allow_nan=False)
    with NamedTemporaryFile(dir=folder,mode="w",delete=False) as tmp:
        tmp.write(raw)
    # First publication is immutable. Corrections require separate review.
    try:
        os.link(tmp.name,folder/f"{day}.json")
    finally:
        Path(tmp.name).unlink()
    return data


if __name__ == "__main__":
    run(Path(sys.argv[1]),Path(sys.argv[2]),date.fromisoformat(sys.argv[3]),datetime.now(timezone.utc))
