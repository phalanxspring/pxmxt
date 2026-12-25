"""QQQ historical displayed-book analogues. No inference of live aggressor side."""
from contextlib import closing
from datetime import datetime
from functools import lru_cache
import json
import math
import sqlite3
from zoneinfo import ZoneInfo

from app.services import flow_history, qqq_history
from app.services.exit_study import read

ET=ZoneInfo("America/New_York")
CAUTION=(
    " qqq_analogues is historical SIP equity classification quality matched to a live "
    "Nasdaq displayed book, not executed flow. Coverage flags are retrospective Qwen concerns. "
    "If classification is sparse or futures disagree with displayed liquidity, reduce reliance "
    "on order flow when comparing similar choices. Never change odds or infer direction. "
)


def caution(context):
    return {k:context[k] for k in ("days","classified","coverage_flags","qwen_reviewed","futures_vs_book")}


GUIDE=(
    " qqq_analogues compares current Nasdaq displayed size imbalance with historical SIP "
    "top-of-book snapshots, different venues. Use as a weak cautionary tie-breaker for "
    "low-maintenance choices. Discount directional exposure facing adverse five-minute "
    "moves or conflicting futures. Reversals refer to historical price moves only. "
    "Pressure is inferred historical equity trade side, never live trade direction. "
    "Qwen coverage flags warn about classification. Missing futures are unknown. "
    "Do not infer option profits, change probabilities, or promote a trade on this alone. "
)


def clock(stamp):
    at=datetime.fromtimestamp(stamp,ET)
    return at.date().isoformat(),at.hour*60+at.minute


def bucket(book):
    imbalance,spread=book["imbalance"],book["spread"]
    if not (-1<=imbalance<=1 and 0<spread<math.inf):
        raise ValueError("Invalid book")
    return (1 if imbalance>.2 else -1 if imbalance<-.2 else 0,spread>.015)


@lru_cache(maxsize=2)
def archive(flow,bars,day,versions):
    with closing(read(bars)) as db:
        prices={d:{b[0]:b[4] for b in json.loads(body)} for d,body in db.execute(
            "SELECT day,bars FROM sessions WHERE symbol='QQQ' AND day<? ORDER BY day DESC LIMIT 210",(day,))}
    rows=[]
    with closing(read(flow)) as db:
        records=db.execute("""SELECT day,stamp,body,review FROM windows WHERE state='complete'
            AND day<? ORDER BY stamp DESC LIMIT 760""",(day,))
        for d,t,body,review in records:
            local,minute=clock(t)
            series=prices.get(d,{})
            if d!=local or t not in series or t-300 not in series:
                continue
            metrics=json.loads(body)
            move=series[t]/series[t-300]-1
            coverage=metrics["coverage"]
            pressure=metrics.get("pressure")
            if not 0<=coverage<=1 or not math.isfinite(move):
                continue
            if coverage<.6 or pressure is None or not -1<=pressure<=1:
                pressure=None
            flag=json.loads(review).get("concern") if review else None
            rows.append((d,minute,bucket(metrics["book"]),move,metrics["move"],pressure,flag))
    return rows


def analogues(rows,minute,key):
    # Choose one per date using only information available at the snapshot.
    nearest={}
    for row in rows:
        day,t,k=row[:3]
        if k!=key or abs(t-minute)>60:
            continue
        if day not in nearest or (abs(t-minute),t)<(abs(nearest[day][1]-minute),nearest[day][1]):
            nearest[day]=row
    cases=list(nearest.values())
    n=len(cases)
    if n<12:
        return None
    signed=[r for r in cases if r[5] is not None]
    strong=[r for r in signed if abs(r[5])>.25]
    directional=[r for r in cases if abs(r[4])>=.0005]
    return dict(days=n,next_5m_up=sum(r[3]>0 for r in cases),next_5m_down=sum(r[3]<0 for r in cases),
                mean_move_bp=round(10000*sum(r[3] for r in cases)/n,2),
                prior_moves=len(directional),reversals=sum(r[3]*r[4]<0 for r in directional),
                classified=len(signed),strong_pressure=len(strong),
                pressure_aligned=sum(r[3]*r[5]>0 for r in strong),
                qwen_reviewed=sum(r[6] is not None for r in cases),
                coverage_flags=sum(r[6]=="coverage" for r in cases))


def evidence(root,now,sample):
    if not sample or not sample.get("nasdaq") or not (root/"flow-enabled").is_file():
        return None
    try:
        if not 0<=now-sample["at"]<=15:
            return None
        day,minute=clock(now)
        key=bucket(sample["nasdaq"])
        flow,bars=root/flow_history.FILE,root/qqq_history.FILE
        rows=archive(flow,bars,day,(flow.stat().st_mtime_ns,bars.stat().st_mtime_ns))
        result=analogues(rows,minute,key)
        if not result:
            return None
        moves={}
        for name in ("/NQ","/ES"):
            item=sample.get("futures",{}).get(name)
            if item and 5<=item["seconds"]<=30 and math.isfinite(item["change"]):
                moves[name]=round(item["change"]*10000,3)
        alignment="unknown"
        if len(moves)==2 and key[0]:
            signs=[key[0]*v for v in moves.values()]
            alignment="agree" if min(signs)>0 else "oppose" if max(signs)<0 else "mixed or flat"
        return dict(result,at=sample["at"],imbalance=sample["nasdaq"]["imbalance"],
                    futures_bp=moves,futures_vs_book=alignment)
    except (OSError,sqlite3.Error,ValueError,TypeError,KeyError,ArithmeticError,AttributeError,IndexError):
        return None


def calibration(rows):
    """Walk forward by whole date. Compare smoothed up frequencies to prior base rate."""
    prior=[]
    scores=[]
    for day in sorted({r[0] for r in rows}):
        current=[r for r in rows if r[0]==day]
        for _,minute,key,move,*_ in current:
            context=analogues(prior,minute,key)
            if not context:
                continue
            estimate=(context["next_5m_up"]+1)/(context["days"]+2)
            baseline=(sum(r[3]>0 for r in prior)+1)/(len(prior)+2)
            actual=int(move>0)
            scores.append((day,(estimate-actual)**2,(baseline-actual)**2))
        prior.extend(current)
    return dict(windows=len(rows),matched=len(scores),days=len({d for d,*_ in scores}),
                brier=round(sum(s[1] for s in scores)/len(scores),5) if scores else None,
                baseline=round(sum(s[2] for s in scores)/len(scores),5) if scores else None)


@lru_cache(maxsize=2)
def diagnostic(root,day,versions):
    return calibration(archive(root/flow_history.FILE,root/qqq_history.FILE,day,versions))


def report(root):
    paths=(root/flow_history.FILE,root/qqq_history.FILE)
    if all(p.is_file() for p in paths):
        return diagnostic(root,str(datetime.now(ET).date()),tuple(p.stat().st_mtime_ns for p in paths))
