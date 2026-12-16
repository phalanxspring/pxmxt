"""Point-in-time research inputs. Missing evidence is never a zero-cost fill or a win."""
from collections import defaultdict
from contextlib import closing
from datetime import datetime
from math import isfinite, log
from statistics import mean
import json

import numpy as np

from app.analytics.desk_models import regime
from app.analytics.research_models import fill_calibration
from app.services import shadow


def local_file(root,name,limit):
    path = root/name
    if not path.is_file():
        return None
    with path.open("rb") as stream:
        data = stream.read(limit+1)
    if len(data)>limit:
        raise ValueError("Research input too large")
    return json.loads(data)


def carry(root,at):
    data = local_file(root,"qqq-carry.json",65536)
    if not data:
        return None
    ts = datetime.fromisoformat(data["as_of"])
    if data["symbol"]!="QQQ" or not ts.tzinfo or not 0<=(at-ts).total_seconds()<=7*86400:
        return None
    curve = data["rates"]
    if not 1<=len(curve)<=64 or not all(0<d<=3650 and -.1<=r<=.25 for d,r in curve):
        raise ValueError("Bad curve")
    if any(a[0]>=b[0] for a,b in zip(curve,curve[1:])):
        raise ValueError("Unsorted curve")
    payments = []
    for when,amount in data["dividends"]:
        dt = datetime.fromisoformat(when)
        if not dt.tzinfo or not 0<amount<100:
            raise ValueError("Bad distribution")
        if dt>at:
            payments.append(((dt-at).total_seconds()/(365*86400),amount))
    return dict(rates=curve,dividends=payments,as_of=data["as_of"])


def terms(source,t,default):
    if not source:
        return default,[]
    days,rates = zip(*source["rates"])
    return float(np.interp(t*365,days,rates)),[(d,c) for d,c in source["dividends"] if d<=t]


def history(root,sample,slot):
    day,raw = shadow.frame(sample,slot)
    current = dict(json.loads(raw),day=day)
    frames = {slot:current}
    past = {}
    if (root/"shadow-v1.sqlite").is_file():
        with closing(shadow.read(root/"shadow-v1.sqlite")) as db:
            past = shadow.history(db,day)
            frames.update({s:dict(json.loads(v),day=day) for s,v in db.execute(
                "SELECT slot,data FROM frames WHERE day=? AND slot<?",(day,slot))})
    returns = []
    for i in range(slot,slot-78,-1):
        if i not in frames or i-1 not in frames or not 270<=frames[i]["at"]-frames[i-1]["at"]<=330:
            break
        returns.append(log(frames[i]["spot"]/frames[i-1]["spot"]))
    state = shadow.regime(frames,slot)
    matches = {}
    if state:
        memory = shadow.train(past)
        matches = {r["rank"]:memory.get(shadow.cohort(current,r,state)) for r in current["rows"]}
    seasonal = [abs(log(f["spot"]/past[i-1]["spot"])) for i,f in past.items()
                if i-1 in past and past[i-1]["day"]==f["day"] and f["phase"]==current["phase"]
                and 270<=f["at"]-past[i-1]["at"]<=330]
    return dict(hmm=regime(returns[::-1]),phase=current["phase"],matches=matches,
                seasonal=mean(seasonal) if len(seasonal)>=20 else None)


def executions(rows,cutoff):
    """Time starts at recorded observation. Treat early cancellation as censored."""
    groups = defaultdict(list)
    for r in rows:
        if r["symbol"]!="QQQ" or not 0<=r["start"]<=r["resolved"]<=cutoff:
            continue
        if r["status"] not in ("filled","expired","cancelled"):
            continue
        groups[r["strategy"]].append(r)
    result = {}
    for strategy,batch in groups.items():
        rates = {}
        for horizon in (30,60,300):
            observations = []
            for r in batch:
                elapsed = r["resolved"]-r["start"]
                if elapsed<horizon and r["status"]!="filled":
                    continue
                observations.append(dict(resolved=r["resolved"],filled=(
                    r["status"]=="filled" and elapsed<=horizon)))
            rates[str(horizon)] = fill_calibration(observations,cutoff)
        costs = [r["slippage"] for r in batch if r["status"]=="filled"
                 and r.get("slippage") is not None and isfinite(r["slippage"])]
        result[strategy] = dict(count=len(batch),rates=rates,
                                slippage=mean(costs) if len(costs)>=100 else None)
    return result


def paper(session,owner,now):
    from sqlalchemy import select
    from app.database.models import ResearchSnapshot
    query = select(ResearchSnapshot).where(ResearchSnapshot.owner==owner,
        ResearchSnapshot.kind=="paper_order").order_by(ResearchSnapshot.id.desc()).limit(1000)
    rows = []
    for rec in session.scalars(query):
        r = rec.payload
        if r.get("state") not in ("simulated_fill","cancelled") or not r.get("day"):
            continue
        t = r["ticket"]
        rows.append(dict(symbol=t["symbol"],strategy=t["strategy"],start=rec.observed_at.timestamp(),
                         resolved=datetime.fromisoformat(r["processed_at"]).timestamp(),
                         status="filled" if r["state"]=="simulated_fill" else "cancelled"))
    return executions(rows,now)


def calibration(db,day):
    """Walk forward. One observed expiry outcome per candidate, equal weight per session."""
    groups = defaultdict(lambda:defaultdict(list))
    for d,body,close in db.execute("""SELECT day,body,close FROM studies WHERE day<?
            AND close IS NOT NULL ORDER BY slot DESC LIMIT 2340""",(day,)):
        for r in json.loads(body)["rows"]:
            if r["expiry"]!=d:
                continue
            key = bucket(r)
            pnl = settlement(r,close)
            groups[key][d].append(float(pnl>0))
    return {key:dict(days=len(days),rate=(sum(mean(v) for v in days.values())+2)/(len(days)+4))
            for key,days in groups.items()}


def bucket(row):
    return row["strategy"],min(9,int(row["raw"]*10))


def settlement(row,close):
    return row["cash"]+sum(l["units"]*max(0,(close-l["strike"])*(1 if l["kind"]=="call" else -1))
                           for l in row["legs"])


def validation(db):
    dates = defaultdict(list)
    for d,body,close in db.execute("""SELECT day,body,close FROM studies WHERE close IS NOT NULL
                                      ORDER BY slot DESC LIMIT 2340"""):
        eligible = [r for r in json.loads(body)["rows"] if r["expiry"]==d]
        if not eligible:
            continue
        top = eligible[0]
        baseline = min(eligible,key=lambda r:r["rank"])
        pnl = settlement(top,close)
        dates[d].append((pnl,settlement(baseline,close),(top["pop"]-int(pnl>0))**2,
                         (top["raw"]-int(pnl>0))**2,pnl-top["ev"]))
    if not dates:
        return None
    means = np.array([np.mean(items,axis=0) for items in dates.values()])
    pnl,base,brier,raw,error = means.mean(axis=0).tolist()
    return dict(sessions=len(dates),cases=sum(map(len,dates.values())),pnl=pnl,base=base,
                brier=brier,raw=raw,error=error)


def peers(root,slot,now):
    """Adjacent synchronized marks only. Estimate joint shocks on supported equity holdings."""
    from app.services.market_context import SYMBOLS
    path = root/"operations.sqlite"
    if not path.is_file():
        return None,None
    with closing(shadow.read(path)) as db:
        frames = {s:json.loads(b) for s,b in db.execute(
            "SELECT slot,body FROM frames WHERE slot<=? ORDER BY slot DESC LIMIT 1560",(slot,))}
    names = ("QQQ",*SYMBOLS)
    matrix = []
    latest = None
    for i,b in frames.items():
        a = frames.get(i-1)
        if not a:
            continue
        changes = {s:log(b[s][0]/a[s][0]) for s in names if s in a and s in b
                   and a[s][0]>0 and b[s][0]>0 and 240<=b[s][1]-a[s][1]<=360
                   and 0<=now-b[s][1] and abs(i*300-b[s][1])<=150}
        if i==slot and now-i*300<=180:
            moves = [v for k,v in changes.items() if k!="QQQ"]
            if moves:
                latest = dict(count=len(moves),up=sum(v>0 for v in moves),move=mean(moves))
        if len(changes)==len(names):
            matrix.append([changes[s] for s in names])
    if len(matrix)<100:
        return latest,None
    covariance = np.cov(np.array(matrix).T)
    if np.min(covariance.diagonal())<=0:
        return latest,None
    return latest,(names,covariance)


def expanded(root,at):
    """Optional local point-in-time constituent and volatility observations."""
    data = local_file(root,"qqq-breadth.json",65536)
    if not data:
        return None
    names = {"AAPL","MSFT","NVDA","AMZN","META","GOOGL","AVGO"}
    values,indices = [],{}
    for name,x in data.items():
        if name not in names|{"VXN","VIX","VVIX"}:
            continue
        end = datetime.fromisoformat(x["at"])
        start = datetime.fromisoformat(x["previous_at"])
        if (not end.tzinfo or not start.tzinfo or not 0<=(at-end).total_seconds()<=90
                or not 240<=(end-start).total_seconds()<=360 or not 0<x["price"]<1e6
                or not 0<x["previous"]<1e6):
            continue
        move = x["price"]/x["previous"]-1
        if name in names:
            values.append(move)
        else:
            indices[name] = [x["price"],move]
    return dict(indices=indices,count=len(values),up=sum(v>0 for v in values),
                move=mean(values) if values else None)


def roll_options(book,rows):
    """Only suggest same-strategy comparisons for an unambiguous matched QQQ vertical."""
    held = [l for l in book if l["kind"] in ("put","call")]
    if len(held)!=2:
        return []
    lo,hi = sorted(held,key=lambda x:x["strike"])
    if (lo["strike"]>=hi["strike"] or lo["units"]!=-hi["units"] or not lo["units"]
            or lo["kind"]!=hi["kind"] or lo["expiry"]!=hi["expiry"]):
        return []
    strategy = ("bull_" if lo["units"]>0 else "bear_")+lo["kind"]
    close_cash = sum(l["units"]*l["mark"]-abs(l["units"])*l["width"]/2 for l in held)
    count = abs(lo["units"])/100
    result = []
    for r in rows:
        if r["strategy"]!=strategy or r["expiry"]<=lo["expiry"] or not r["size"]>=count:
            continue
        result.append(dict(rank=r["rank"],expiry=r["expiry"],net=close_cash+r["cash"]*count,
                           risk=r["risk"]*count,tail=r["es"]*count,blocked=bool(r["failures"])))
    return sorted(result,key=lambda x:(x["blocked"],x["tail"],-x["net"]))[:3]
