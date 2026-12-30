"""Read-only QQQ shadow experiments. Never imported by the paper application."""
from collections import Counter, defaultdict
from datetime import date
from functools import lru_cache
import json
import math
from statistics import mean

import numpy as np

from app.analytics.session_paper import Contract, screen
from app.market_calendar import MarketCalendar, get_market_session
from app.services.paper_limits import side
from app.services.scan_evidence import FOLDER
from review import qqq_seconds as stops
from review.qqq_regime_check import classify

FIRST = date(2026, 12, 31)
BLOCKS = ("regime", "selection", "persistence", "reversal", "stops",
          "asymmetry", "strike", "analogues", "suspension", "allocation")


def features(prices):
    changes = np.diff(np.log(prices), axis=-1)
    return np.stack((changes.sum(-1), changes[..., -2:].sum(-1),
                     np.linalg.norm(changes, axis=-1)), axis=-1)


def forecast(points, start, slot, bars):
    """Use only completed quote slots. Align historical bar opens to quote clocks."""
    n = (slot-start)//300
    times = range(slot-2100, slot, 300)
    if n < 7 or any(t not in points for t in times):
        return None
    x = features([points[t] for t in times])
    paths = [b[n-7:n+3, 1] for b in bars if len(b) >= n+3 and b[0,0] < start]
    if len(paths) < 40:
        return None
    p = np.array(paths)
    ref = features(p[:, :7])
    dist = np.linalg.norm((ref-x)/ref.std(axis=0).clip(min=1e-7), axis=1)
    peers = np.argsort(dist, kind="stable")[:20]
    move, recent, rv = x
    trend = "range" if abs(move) <= rv else "rising" if move > 0 else "falling"
    change = p[:, -1]/p[:, 6]-1
    sign = int(np.sign(move))
    sample = change[peers]*sign
    return dict(regime=classify((trend, rv), ref[:, 2]), direction=sign,
                move_bp=round(float(move)*10000, 2), recent_bp=round(float(recent)*10000, 2),
                volatility_bp=round(float(rv)*10000, 2), peers=len(peers), history=len(paths),
                persistence=(int((sample>0).sum())+1)/22 if sign else None,
                reversal=(int((sample<0).sum())+1)/22 if sign else None,
                base=(int((change*sign<0).sum())+1)/(len(paths)+2) if sign else None,
                median_bp=round(float(np.median(change[peers]))*10000, 2))


def scored(points, frames):
    losses = []
    for t, f in frames.items():
        if f["direction"] and t+600 in points:
            turn = int((points[t+600]-points[t-300])*f["direction"] < 0)
            losses.append([(f[k]-turn)**2 for k in ("reversal","base")])
    return dict(n=len(losses), reversal_brier=mean(x[0] for x in losses) if losses else None,
                baseline_brier=mean(x[1] for x in losses) if losses else None)


def asymmetry(values):
    wins = [v for v in values if v>0]
    losses = [-v for v in values if v<0]
    w, l = mean(wins) if wins else None, mean(losses) if losses else None
    return dict(n=len(values), net=round(sum(values),2) if values else None,
                mean_net=round(mean(values),2) if values else None,
                average_win=w, average_loss=l, loss_in_wins=l/w if w and l else None,
                break_even=l/(l+w) if w and l else None)


@lru_cache(maxsize=2)
def prior(root, day):
    from review.shadow_engine import edge, query, load_trials, midpoints, history
    groups = defaultdict(list)
    invalid = Counter()
    for file, names in ((edge.FILE, ("QQQ",)), (edge.STUDY, edge.ARMS)):
        dates = query(root/file, "SELECT DISTINCT day FROM trials WHERE day<? ORDER BY day DESC LIMIT 20",
                      (str(day),))
        for d, in dates:
            session = get_market_session(MarketCalendar.NYSE, date.fromisoformat(d))
            if not session:
                continue
            end = session.market_close.timestamp()
            arms, issues = load_trials(root, session, end, file, names)
            invalid.update(issues)
            points = midpoints(root, d, end)
            labels = {}
            for arm, rows in arms.items():
                for r in rows:
                    if r["net"] is None:
                        continue
                    key = (arm, r["style"])
                    groups[key].append((d, r["net"]))
                    t = r["slot"]*300
                    if t not in labels:
                        labels[t] = forecast(points, int(session.market_open.timestamp()), t,
                                             history(root, date.fromisoformat(d)))
                    if labels[t]:
                        groups[(*key,labels[t]["regime"])].append((d,r["net"]))
    return {k:dict(asymmetry([v for _,v in g]), days=len({d for d,_ in g}))
            for k,g in groups.items()}, dict(invalid)


def qualified(profile):
    return bool(profile) and profile["days"] >= 3 and profile["n"] >= 10


def evaluate(style, x, frame, profiles, arm):
    """Opening fields only. Tape can veto but never create positive expected dollars."""
    directional = frame["regime"].split()[0] != "range"
    aligned = not directional or side(style) == frame["direction"]
    matched = profiles.get((arm,style,frame["regime"]))
    general = profiles.get((arm,style))
    ref = matched if qualified(matched) else general if qualified(general) else None
    n = min(40, ref["n"]) if ref else 0
    score = (20*x["ev"] + (n*ref["mean_net"] if ref else 0))/(20+n)
    ratio = x["stop"]/x["target"]
    payout = ratio <= 3 and (not ref or ref["loss_in_wins"] is None or ref["loss_in_wins"] <= 3)
    stable = not directional or (frame["persistence"] >= .5 and frame["reversal"] <= .4)
    return dict(regime=aligned, selection=bool(aligned and stable and score>0 and payout),
                persistence=not directional or frame["persistence"] >= .5,
                reversal=not directional or frame["reversal"] <= .4,
                asymmetry=bool(payout), suspension=not (qualified(matched) and matched["mean_net"] < 0),
                expected=round(float(score),2), stop_in_targets=round(float(ratio),3),
                history="matched" if ref and ref is matched else "strategy" if ref else "cold")


@lru_cache(maxsize=96)
def candidates(path, stamp, session, slot):
    if path.stat().st_size>262144:
        raise ValueError
    d=json.loads(path.read_bytes())
    if d["symbol"]!="QQQ" or d["slot"]!=slot or int(d["at"]//300)!=slot:
        raise ValueError
    pool={}
    quotes=[Contract(**q) for q in d["contracts"]]
    best=screen("QQQ",session,d["at"],d["spot"],d["spot_at"],quotes,pool=pool)
    if {k:v["legs"] for k,v in best.items()}!=d["picks"]:
        raise ValueError
    return pool


def strike_menu(pool, frame, minutes):
    result = {}
    for k, rows in pool.items():
        def score(x):
            # Favor buffer on credit spreads during volatile or opposing conditions.
            short = [abs(off)/x["spot"]*10000 for off,(_,sign) in zip(x["strike_offsets"],x["legs"]) if sign<0]
            buffer = min(short,default=0)
            scale = frame["volatility_bp"]*math.sqrt(minutes/30)
            adverse = side(k)*frame["direction"]<0
            threshold = scale*(1.5 if adverse else 1)
            credit = x["cash"]>0
            safe = not credit or (x["strike_offsets"][-1]*(-side(k)) >= 0 and buffer>=threshold)
            return safe, x["ev"], -x["risk"]
        pick = max(rows, key=score)
        if score(pick)[0]:
            result[k]=pick
    return result


def compare(pairs):
    if not pairs:
        return dict(matched=0,net=None,baseline=None,delta=None,stressed_delta=None)
    base=sum(r["net"] for r,_ in pairs)
    net=sum(r["net"] for r,keep in pairs if keep)
    return dict(matched=len(pairs), kept=sum(int(keep) for _,keep in pairs),
                baseline=round(base,2),net=round(net,2),delta=round(net-base,2),
                stressed_delta=round(net-base+sum(2*r["legs"] for r,keep in pairs if not keep),2),
                wins=sum(r["net"]>0 for r,keep in pairs if keep),
                forgone=round(sum(max(0,r["net"]) for r,keep in pairs if not keep),2))


def stop_rule(style, x):
    if style in ("bear_call", "bull_put", "short_put"):
        return "adaptive" if x["stop"] <= 3*x["target"] else "confirmed"
    return "profit_lock" if x["stop"] <= 3*x["target"] else "half_stop"


def portfolio(arm, rows, frames, menus, profiles, samples):
    decisions=defaultdict(list)
    results=defaultdict(list)
    regimes=defaultdict(list)
    rules=defaultdict(list)
    chosen=defaultdict(list)
    stop_hits=Counter()
    held=[]
    missing=Counter()
    for r in sorted(rows,key=lambda x:(x["entered"],x["style"])):
        if r["underlying"]!="QQQ":
            continue
        k=r["style"]
        done=r["net"] is not None
        if done:
            results[k].append(r["net"])
            sample=samples.get((arm,k,r["slot"],"QQQ",r["entered"]))
            if sample:
                rules[k].append(sample)
                # Restrict the proposed exit to observed pre-trigger evidence.
                rule=stop_rule(k,r["x"])
                if rule in sample["results"]:
                    stop_hits[k]+=1
                    proposed=sample["results"][rule].get(1)
                    if proposed is not None:
                        chosen[k].append((sample,proposed))
            else:
                missing["stop_archive"]+=1
        else:
            missing["unsettled"]+=1
        t=r["slot"]*300
        if t not in frames:
            missing["regime"]+=1
            continue
        f=frames[t]
        if done:
            regimes[f["regime"],k].append(r["net"])
        flags=evaluate(k,r["x"],f,profiles,arm)
        held=[x for x in held if x["closed"] is None or x["closed"]>=r["entered"]]
        budget=300 if "elevated" in f["regime"] or (f["reversal"] or 0)>.4 else 500
        take=(flags["selection"] and flags["suspension"] and
              sum(x["risk"] for x in held)+r["risk"]<=budget)
        if take:
            held.append(r)
        if done:
            for key in ("regime","selection","asymmetry","persistence","reversal","suspension"):
                decisions[key].append((r,flags[key]))
            decisions["allocation"].append((r,take))
            for multiple in (2,4,5):
                decisions[f"ratio_{multiple}"].append((r,flags["stop_in_targets"]<=multiple))
            if t in menus:
                decisions["strike"].append((r,menus[t].get(k,{}).get("legs")==r["x"]["legs"]))
            else:
                missing["strike_menu"]+=1
    stop_scores={}
    for k,items in rules.items():
        summary=stops.summarize(items)
        stop_scores[k]=dict(selected_hits=stop_hits[k],selected_score=stops.score(chosen[k]),
            selected_unpriced=stop_hits[k]-len(chosen[k]),observed=len(items)-summary["unobserved"],
            rules={name:dict(hits=v["triggered"],one_second=v["by_delay"]["1"])
                   for name,v in summary["rules"].items()})
    return dict(by_strategy={k:asymmetry(v) for k,v in results.items()},
                by_regime={f"{g} · {k}":asymmetry(v) for (g,k),v in regimes.items()},
                filters={k:compare(decisions[k]) for k in BLOCKS if k not in ("analogues","stops")},
                sensitivity={k:compare(v) for k,v in decisions.items() if k.startswith("ratio_")},
                stops=stop_scores, missing=dict(missing))


def study(engine, session, now, groups):
    from review.shadow_engine import midpoints, history, ARMS
    day=session.session_date
    start,end=int(session.market_open.timestamp()),int(session.market_close.timestamp())
    until=min(now,end)
    points=midpoints(engine.root,day,until)
    training=history(engine.root,day)
    profiles,invalid=prior(engine.root,day)
    frames,menus={},{}
    missed=Counter()
    plans=[]
    last_decisions={}
    for t in range(start,min(int(until)+1,end-1200),300):
        f=forecast(points,start,t,training)
        if f is None:
            missed["warmup" if t<start+2100 else "insufficient_data"]+=1
            continue
        frames[t]=f
        path=engine.root/FOLDER/f"{t//300}-QQQ.json"
        if not path.is_file() or path.stat().st_mtime>until:
            missed["absent_scan"]+=1
            continue
        try:
            pool=candidates(path,path.stat().st_mtime_ns,session,t//300)
            menus[t]=strike_menu(pool,f,(end-t)/60)
        except (ValueError,TypeError,KeyError,ArithmeticError,OSError):
            missed["invalid_scan"]+=1
            continue
        ranks={}
        for arm in ARMS:
            scores={k:evaluate(k,x,f,profiles,arm) for k,x in menus[t].items()}
            last_decisions[arm]=scores
            picks=[k for k,v in scores.items() if v["selection"] and v["suspension"]]
            ranks[arm]=sorted(picks,key=lambda k:(-scores[k]["expected"],k))
        plans.append(dict(slot=t,ranking=ranks,offsets={k:x["strike_offsets"] for k,x in menus[t].items()}))
    return dict(version=1,day=str(day),at=now,mode="shadow",blocks=BLOCKS,
                latest_scores=last_decisions,latest_slot=plans[-1]["slot"] if plans else None,
                closed=now>=end,frames=frames,plans=plans,coverage=dict(missed),
                prior_invalid=invalid,prior_groups=len(profiles),qualified=sum(bool(qualified(p)) for p in profiles.values()),
                forecasts=scored(points,frames),
                portfolios={a:portfolio(a,rows,frames,menus,profiles,engine.cached) for a,rows in groups.items()})
