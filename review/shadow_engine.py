"""Independent read-only shadow worker. Never called from the hosted application."""
import json
import logging
import os
import shutil
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.market_calendar import MarketCalendar, get_market_session
from app.services.market_snapshots import FILE as MARKET
from review import qqq_edge as edge, qqq_forecast as forecast, qqq_seconds as stops
from review.qqq_allocation import snapshot
from review.qqq_audit import grid
from review.qqq_delay import receipt
from review.qqq_gates import gates
from review.qqq_scenarios import contract

MODELS = ("volatility", "execution", "adaptive", "allocation")
ARMS = ("operational", *edge.ARMS)
RESERVE = 5*1024**3
LOG = logging.getLogger(__name__)


def query(path,sql,params):
    # Release the source read lock before parsing or running any models.
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=.05)) as db:
        db.execute("PRAGMA query_only=ON")
        return db.execute(sql,params).fetchall()


@lru_cache(maxsize=2)
def history(root,day):
    data = query(root/"historical-qqq-v1.sqlite",
        "SELECT day,bars FROM sessions WHERE symbol='QQQ' AND day<? ORDER BY day DESC LIMIT 150",
        (str(day),))
    out = []
    for d,raw in reversed(data):
        try:
            out.append(grid(d,json.loads(raw)))
        except (TypeError,ValueError):
            continue
    return out


def midpoints(root,day,until):
    points = {}
    for slot,at,raw in query(root/MARKET,
            "SELECT slot,received,body FROM quotes WHERE day=? AND phase='Regular' "
            "AND state='received' AND batch=0 AND received<=? ORDER BY slot",(str(day),until)):
        q = json.loads(raw).get("QQQ")
        if not q or q.get("fresh") is not True or q.get("realtime") is not True:
            continue
        if (all(edge.finite(q.get(k)) for k in ("at","bid","ask")) and
                slot<=q["at"]<=at<slot+300 and at-q["at"]<=30 and 0<q["bid"]<=q["ask"]):
            points[slot] = (q["bid"]+q["ask"])/2
    return points


def predict(points,training,start,length):
    """Live proxy using sampled mids for current prices, prior completed bars for training."""
    usable = [b for b in training if len(b)==length][-120:]
    if len(usable)<forecast.MIN_PRIOR:
        return dict(status="short history",dates=len(usable),forecasts=[])
    if start not in points and any(t > start for t in points):
        return dict(status="missing opening midpoint", dates=len(usable), forecasts=[],
                    scored=0, model_mae=None, baseline_mae=None)
    forecasts = []
    for n in range(6,length-forecast.HORIZON+1):
        slot = start+300*n
        recent = [points.get(slot-300*i) for i in range(6,-1,-1)]
        if start not in points or None in recent:
            continue
        observed = [v for k,v in points.items() if start<=k<=slot]
        x = np.array([np.log(recent[-1]/points[start]),np.log(recent[-1]/recent[-4]),
                      np.log(max(observed)/min(observed)),np.linalg.norm(np.diff(np.log(recent)))])
        X = np.array([forecast.features(b[:n]) for b in usable])
        Y = np.array([forecast.target(b,n) for b in usable])
        f = forecast.predict(x,X,Y)
        future = [points.get(slot+300*i) for i in range(7)]
        realized = None if None in future else float(np.linalg.norm(np.diff(np.log(future)))*10000)
        forecasts.append(dict(slot=slot,vol_bp=f["vol"],base_bp=f["baseline_vol"],
                              realized_bp=realized,observations=len(observed)))
    priced = [f for f in forecasts if f["realized_bp"] is not None]
    def error(key):
        return round(sum(abs(f[key]-f["realized_bp"]) for f in priced)/len(priced),4) if priced else None
    return dict(status="sampled midpoint proxy" if forecasts else "waiting for seven consecutive quotes",
                dates=len(usable),forecasts=forecasts,scored=len(priced),model_mae=error("vol_bp"),
                baseline_mae=error("base_bp"))


def load_trials(root,session,until,file,arms):
    day = str(session.session_date)
    groups = defaultdict(list)
    issues = Counter()
    data = query(root/file,"""SELECT t.symbol,t.style,t.slot,t.entered,t.terms,t.net,t.closed,
        t.reason,s.decided,s.terms FROM trials t LEFT JOIN signals s
        ON s.day=t.day AND s.symbol=t.symbol AND s.style=t.style AND s.slot=t.slot AND s.state='entered'
        WHERE t.day=? AND t.entered<=? ORDER BY t.entered,t.slot,t.style,t.symbol""",(day,until))
    for symbol,style,slot,entered,raw,net,closed,reason,at,initial in data:
        if symbol not in arms:
            continue
        arm = "operational" if file==edge.FILE else symbol
        underlying = "NDXP" if symbol=="NDX" else "QQQ"
        try:
            x = json.loads(raw)
            signal = json.loads(initial)
            if not (session.market_open.timestamp()<=at<entered<session.market_close.timestamp()
                    and edge.finite(x["risk"]) and 0<x["risk"]<=500):
                raise ValueError
            done = closed is not None and closed<=until and reason and reason!="unresolved"
            if "opening_cost" not in x and not reason and "times" not in x:
                x["opening_cost"] = x["cost"]/2
            if not edge.finite(x["opening_cost"]) or x["opening_cost"]<0:
                raise ValueError
            r = dict(day=day,style=style,slot=slot,entered=entered,legs=len(x["legs"]),
                     risk=x["risk"],ev=x["ev"],cost=x["cost"],x=x,underlying=underlying,
                     net=net if done else None,closed=closed if done else None)
            if done:
                if not edge.finite(net):
                    raise ValueError
                receipt(r,at,signal,underlying)
            r["decision_spot"] = signal.get("spot")
            r["managed_pick"] = signal.get("managed_pick")
            flags,friction = gates(r,at,signal)
            r["contract"] = contract(r,root_symbol=underlying)
            r["cost_pass"] = flags["half_target"]
            r["cost_score"] = round(1-(friction+2*r["legs"])/x["target"],5)
            r["buffered"] = flags["depth_two"] and friction+2*r["legs"]<=x["target"]/2 and flags["stressed_inside_stop"]
            r["unresolved"] = reason=="unresolved"
            groups[arm].append(r)
        except (KeyError,ValueError,TypeError,OverflowError,ZeroDivisionError):
            issues[arm] += 1
    return groups,issues


def outcome(rows):
    closed = [r for r in rows if r["closed"] is not None]
    return dict(accepted=len(rows),closed=len(closed),wins=sum(r["net"]>0 for r in closed),
                net=round(sum(r["net"] for r in closed),2) if closed else None,
                stressed=round(sum(r["net"]-2*r["legs"] for r in closed),2) if closed else None)


def allocate(rows,cap,adaptive):
    held,kept = [],[]
    realized = peak = 0.
    for r in rows:
        t = r["entered"]
        realized += sum(a["net"] for a in held if a["closed"] is not None and a["closed"]<=t)
        held = [a for a in held if a["closed"] is None or a["closed"]>t]
        limit = cap + (min(0,realized) if adaptive else 0)
        current = held+[r]
        gross = sum(a["risk"] for a in current)
        if gross>limit:
            continue
        if adaptive:
            # Never shock an index option using ETF spot. Sum separate adverse scenarios.
            by_root = defaultdict(list)
            for a in current:
                by_root[a["underlying"]].append(a)
            loss = sum(snapshot(v,t,v[-1]["contract"]["spot"])["worst_loss"] for v in by_root.values())
            if loss>limit*.75:
                continue
        peak = max(peak,gross)
        held = current
        kept.append(r)
    return dict(outcome(kept),peak=round(peak,2),skipped=len(rows)-len(kept))


def execution(rows):
    return dict(recorded=outcome(rows),half_target=outcome([r for r in rows if r["cost_pass"]]),
        buffered=outcome([r for r in rows if r["buffered"]]),
        scores=[dict(slot=r["slot"],style=r["style"],root=r["underlying"],score=r["cost_score"],
                     half_target=r["cost_pass"],buffered=r["buffered"]) for r in rows])


class Engine:
    def __init__(self,root):
        self.root = root
        self.day = None
        self.cached = {}
        self.prices = None
        self.vol = None
        self.trials = {}

    def load_seconds(self,start,end):
        # The recorder flushes ten seconds at a time. Retain only this day's captures.
        first = max(self.data,default=start-1)+1
        while first<=end:
            last = min(end,first+599)
            rows = query(self.root/stops.ARCHIVE,
                "SELECT at,captured,body,missing FROM seconds WHERE at BETWEEN ? AND ? ORDER BY at",
                (first,last))
            for second,at,books,missing in rows:
                self.data[second] = (at,books,missing)
            first = last+1

    def adaptive(self,arm,rows,until):
        finished = []
        active = []
        def sample(second):
            if second in self.data:
                at,books,missing = self.data[second]
                return at,json.loads(books),json.loads(missing)
        for r in rows:
            key = (arm,r["style"],r["slot"],r["underlying"],r["entered"])
            trigger = min(until,r["x"].get("trigger",until))
            if r["closed"] is not None and key in self.cached:
                item = self.cached[key]
            else:
                item = stops.simulate(dict(r,x=dict(r["x"],trigger=trigger)),sample)
                if r["closed"] is not None and trigger==r["x"]["trigger"] and max(self.data,default=0)>=trigger:
                    self.cached[key] = item
            if r["closed"] is not None:
                finished.append(item)
            else:
                active.append(dict(style=r["style"],slot=r["slot"],root=r["underlying"],
                                   unresolved=r["unresolved"],marks=item["marks"],hits=list(item["results"])))
        return dict(archive_through=max(self.data,default=None),active=active,
                    closed=stops.summarize(finished),
                    alternatives=[dict(day=a["day"],marks=a["marks"],net=a["net"],
                                       alternative_net=a["results"]) for a in finished])

    def evaluate(self,session,now):
        day = session.session_date
        start,end = int(session.market_open.timestamp()),int(session.market_close.timestamp())
        if day!=self.day:
            self.day,self.data,self.cached,self.prices,self.vol = day,{}, {},None,None
        until = min(now,end)
        self.trials = {}
        out = dict(day=str(day),at=now,phase="closed" if now>=end else "regular",
                   errors={},portfolios={})
        def attempt(name,fn):
            try:
                return fn()
            except Exception as ex:
                out["errors"][name] = type(ex).__name__
                return None
        def volatility():
            points = midpoints(self.root,day,until)
            if points!=self.prices:
                self.vol = predict(points,history(self.root,day),start,(end-start)//300)
                self.prices = points
            return self.vol
        out["volatility"] = attempt("volatility",volatility)
        if (self.root/stops.ARCHIVE).is_file():
            attempt("seconds",lambda:self.load_seconds(start,int(until)-1))
        elif until>start+60:
            out["errors"]["seconds"]="missing archive"
        latest = max(self.data,default=None)
        if until>start+60 and (latest is None or until-latest>45):
            out["errors"].setdefault("seconds","no recent samples")
        for file,arms in ((edge.FILE,("QQQ","NDX")),(edge.STUDY,edge.ARMS)):
            data = attempt(file,lambda:load_trials(self.root,session,until,file,arms))
            if data is None:
                continue
            groups,issues = data
            for arm in (("operational",) if file==edge.FILE else arms):
                rows = groups[arm]
                self.trials[arm] = rows
                if issues[arm]:
                    out["errors"][arm+" receipts"]="invalid evidence"
                out["portfolios"][arm] = dict(invalid=issues[arm],execution=execution(rows),
                    allocation=attempt(arm+" allocation",lambda:{
                        f"{kind}_{cap}":allocate(rows,cap,kind=="adaptive")
                        for cap in (500,750,1000) for kind in ("fixed","adaptive")}),
                    adaptive=attempt(arm+" adaptive",lambda:self.adaptive(arm,rows,until)))
        return out


def save(folder,name,value):
    if shutil.disk_usage(folder).free<=RESERVE:
        raise OSError("disk reserve")
    tmp = folder/(name+".tmp")
    tmp.write_text(json.dumps(value,allow_nan=False,separators=(",",":")))
    tmp.replace(folder/name)


def step(engine,folder,now):
    local = datetime.fromtimestamp(now,edge.ET)
    day = local.date()
    session = get_market_session(MarketCalendar.NYSE,day)
    status = dict(at=now,day=str(day),models=MODELS,phase="non-session",errors={})
    delay = 60
    if session:
        start,end = session.market_open.timestamp(),session.market_close.timestamp()
        status.update(open=start,close=end)
        if now<start:
            status["phase"]="premarket"
            try:
                status["history_dates"]=len(history(engine.root,day))
                if status["history_dates"]<forecast.MIN_PRIOR:
                    status["errors"]["history"]="short history"
            except Exception as ex:
                status["errors"]["history"]=type(ex).__name__
            delay=min(60,max(1,start-now))
        elif now<end+3600 or not (folder/f"{day}.json").exists():
            report = engine.evaluate(session,now)
            save(folder,f"{day}.json",report)
            status.update(phase=report["phase"],errors=report["errors"],
                          portfolios=len(report["portfolios"]),archive_through=max(engine.data,default=None))
            delay=15 if now<end+120 else 60
        else:
            status["phase"]="settled"
    from review import bullish_shadow
    status["bullish_filter"] = "scheduled"
    if session and day >= bullish_shadow.FIRST and status["phase"] in ("regular", "closed"):
        try:
            invalid = {a:v["invalid"] for a,v in report["portfolios"].items()}
            result = bullish_shadow.study(engine.root, session, now, engine.trials, invalid)
            save(folder, f"bullish-filter-{day}.json", result)
            status["bullish_filter"] = now
            if not result["prior_available"] or set(invalid) != set(ARMS) or any(
                    p["invalid"] or p["total"]["unknown"] for p in result["portfolios"].values()):
                status["errors"]["bullish_filter"] = "incomplete evidence"
        except Exception as ex:
            status["errors"]["bullish_filter"] = type(ex).__name__
    # Independent stream of research outputs. A failure cannot erase the base report.
    from review import regime_shadow
    status["managed_edge"]="scheduled"
    status["qwen_attribution"]="scheduled"
    status["regime_study"]="scheduled"
    if session and day>=regime_shadow.FIRST and status["phase"] in ("regular","closed"):
        path=f"regime-{day}.json"
        try:
            if now-getattr(engine,"last_regime",0)>=60 or not (folder/path).is_file():
                research=regime_shadow.study(engine,session,now,engine.trials)
                if set(research["portfolios"])!=set(ARMS):
                    raise ValueError("incomplete ledgers")
                save(folder,path,research)
                engine.last_regime=now
                try:
                    from review import managed_edge
                    study=managed_edge.study(engine,folder,session,now,research["frames"],report)
                    recorded=time.time()
                    for ledger in study["portfolios"].values():
                        if ledger["stop_plan"]["at"]==now:
                            ledger["stop_plan"]["at"]=recorded
                        for decision in ledger["decisions"].values():
                            if decision["at"]==now:
                                decision["at"]=recorded
                    save(folder,f"managed-edge-{day}.json",study)
                    engine.last_edge=now
                except Exception as ex:
                    engine.last_edge=type(ex).__name__
            edge_stamp=getattr(engine,"last_edge",None)
            if edge_stamp==engine.last_regime:
                status["managed_edge"]=edge_stamp
            else:
                status["errors"]["managed_edge"]=edge_stamp or "no output"
            if engine.last_regime==now:
                try:
                    from review import qwen_attribution
                    attribution=qwen_attribution.study(engine,session,now,research["frames"])
                    attribution["receipt_gaps"]={a:v["invalid"] for a,v in report["portfolios"].items()}
                    save(folder,f"qwen-attribution-{day}.json",attribution)
                    engine.last_attribution=now
                except Exception as ex:
                    engine.last_attribution=type(ex).__name__
            stamp=getattr(engine,"last_attribution",None)
            if stamp==engine.last_regime:
                status["qwen_attribution"]=stamp
            else:
                status["errors"]["qwen_attribution"]=stamp or "no output"
            status["regime_study"]=engine.last_regime
        except Exception as ex:
            status["errors"]["regime_study"]=type(ex).__name__
    status["profit_study"]="scheduled"
    if session and str(day)>="2026-12-31" and status["phase"] in ("regular","closed"):
        try:
            from review import profit_shadow
            if now-getattr(engine,"last_profit",0)>=60 or not (folder/f"profit-{day}.json").exists():
                profit_shadow.update(engine,folder,session,now,report)
                engine.last_profit=now
            status["profit_study"]=engine.last_profit
        except Exception as ex:
            status["errors"]["profit_study"]=type(ex).__name__
    status["put_recovery"]="scheduled"
    if session and str(day)>="2026-12-31" and status["phase"] in ("regular","closed"):
        try:
            from review import put_recovery
            path=f"put-recovery-{day}.json"
            if now-getattr(engine,"last_put",0)>=60 or not (folder/path).is_file():
                research=put_recovery.study(engine,session,now)
                save(folder,path,research)
                engine.last_put=now
            status["put_recovery"]=engine.last_put
        except Exception as ex:
            status["errors"]["put_recovery"]=type(ex).__name__
    save(folder,"status.json",status)
    return delay


def main():
    os.umask(0o077)
    root,folder = (Path(p).resolve() for p in sys.argv[1:])
    if root==folder or root in folder.parents or folder in root.parents:
        raise ValueError("Separate output required")
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    def read_only(event,args):
        if event=="sqlite3.connect":
            uri = str(args[0])
            if not uri.startswith(root.as_uri()+"/") or not uri.endswith("?mode=ro"):
                raise PermissionError("Only read-only research archives permitted")
        if event in ("socket.connect","socket.sendto","subprocess.Popen","os.system"):
            raise PermissionError("No outbound access")
    sys.addaudithook(read_only)
    engine = Engine(root)
    while True:
        try:
            delay = step(engine,folder,time.time())
        except Exception as ex:
            LOG.error("Shadow update failed (%s)",type(ex).__name__)
            delay = 30
        time.sleep(delay)


if __name__=="__main__":
    main()
