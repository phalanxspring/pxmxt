"""Prospective QQQ policy comparison with identical delayed observation slots."""
from collections import defaultdict
from contextlib import closing
import json
import os
import sqlite3
import time

from app.analytics.session_paper import impact
from app.services import ai_research as ai, history_options, flow_context
from app.services.execution_evidence import book,cross
from app.services.exit_study import read
from app.services.qqq_history import encode

FILE="qqq-flow-pairs-v1.sqlite"


def store(root):
    path=root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    db=sqlite3.connect(path,timeout=1)
    db.execute("""CREATE TABLE IF NOT EXISTS pairs(slot INTEGER PRIMARY KEY,day TEXT,
        evidence TEXT,candidates TEXT,baseline TEXT,scored TEXT,challenger TEXT)""")
    return db


async def compare(root,slot,day,context,best,answers,instruction,payload,fields):
    # Called only after the real study has committed its decisions.
    candidates={k:dict(legs=x["legs"],decision=answers[k]) for k,x in best.items() if k in answers}
    with closing(store(root)) as db:
        with db:
            if not db.execute("INSERT OR IGNORE INTO pairs VALUES(?,?,?,?,NULL,NULL,NULL)",
                              (slot,day,encode(context),encode(candidates))).rowcount:
                return
        if (root/"pause-ai").exists() or (root/"pause-auto-paper").exists():
            return
        control=await ai.ask("comparison",instruction,payload,fields)
        if time.time()<(slot+1)*300:
            with db:
                db.execute("UPDATE pairs SET baseline=? WHERE slot=?",(encode(control),slot))
            if (root/"pause-ai").exists() or (root/"pause-auto-paper").exists():
                return
            enriched=await ai.ask("comparison",instruction+flow_context.GUIDE,
                                  dict(payload,qqq_analogues=context),fields)
            if time.time()<(slot+1)*300:
                with db:
                    db.execute("UPDATE pairs SET challenger=? WHERE slot=?",(encode(enriched),slot))
                return control,enriched


def observed(db,slot):
    data=ai.read_sample(db,slot)
    if not data:
        return {}
    at,chain,_=history_options.parse(data)
    if int(at.timestamp())//300!=slot:
        return {}
    quotes=book(at,chain)
    sizes={q.contract.contract_symbol:min(q.bid_size or 0,q.ask_size or 0) for q in chain.contracts}
    return {n:(t,b,a,sizes[n]) for n,(t,b,a) in quotes.items() if sizes[n]>=1}


def score(candidates,control,opening,closing,after,challenger):
    results={}
    for style,x in candidates.items():
        legs=x["legs"]
        entry=cross(legs,opening,True,after)
        if entry is None or style not in control:
            continue
        exit_cash=cross(legs,closing,False,max(opening[n][0] for n,_ in legs))
        if exit_cash is None:
            continue
        cost=sum(.65+impact(*quotes[n][1:]) for n,_ in legs for quotes in (opening,closing))
        net=round(entry+exit_cash-cost,2)
        results[style]=[net,control[style]=="include",x["decision"]=="include",
                        challenger[style]=="include" if style in challenger else None]
    return results


def step(root,now):
    if not (root/FILE).is_file() or not (root/"samples.sqlite").is_file():
        return 300
    with closing(store(root)) as db,closing(read(root/"samples.sqlite")) as src:
        rows=db.execute("""SELECT slot,candidates,baseline,challenger FROM pairs WHERE scored IS NULL
            AND baseline IS NOT NULL AND slot<=? ORDER BY slot LIMIT 8""",
            (int(now.timestamp())//300-3,)).fetchall()
        for slot,candidates,baseline,challenger in rows:
            try:
                scored=score(json.loads(candidates),json.loads(baseline),observed(src,slot+1),
                             observed(src,slot+2),(slot+1)*300,json.loads(challenger or "{}"))
            except (ValueError,KeyError,TypeError,ArithmeticError):
                scored={}
            with db:
                db.execute("UPDATE pairs SET scored=? WHERE slot=?",(encode(scored),slot))
    return 15 if len(rows)==8 else 90


def report(root):
    if not (root/FILE).is_file():
        return None
    with closing(read(root/FILE)) as db:
        rows=db.execute("""SELECT day,candidates,baseline,scored FROM pairs WHERE day IN
            (SELECT DISTINCT day FROM pairs ORDER BY day DESC LIMIT 20)""").fetchall()
    groups=defaultdict(list)
    missing=pending=blind=0
    for day,raw,baseline,scored in rows:
        if baseline is None:
            blind+=1
        elif scored is None:
            pending+=1
        else:
            matches=json.loads(scored)
            missing+=len(json.loads(raw))-len(matches)
            for style,(net,before,after,shadow) in matches.items():
                groups[style].append((day,net,before,after,shadow))
    results=[]
    for style,values in sorted(groups.items()):
        base=sum(v for _,v,b,_,_ in values if b)
        enriched=sum(v for _,v,_,a,_ in values if a)
        results.append(dict(strategy=style,days=len({d for d,*_ in values}),matched=len(values),
            shadow_n=sum(s is not None for *_,s in values),
            shadow_delta=round(sum(v*(s-b) for _,v,b,_,s in values if s is not None),2),
            changes=sum(a!=b for _,_,b,a,_ in values),baseline=round(base,2),enriched=round(enriched,2),
            delta=round(enriched-base,2)))
    return dict(scans=len(rows),pending=pending,missing=missing,no_control=blind,groups=results)


def comparison_period(root,start,end,*,quant=False):
    """Matched-only comparison. Sum in cents, group by Eastern date or intraday scan."""
    from datetime import datetime,timezone
    import math
    from app.analytics.session_paper import STYLES

    coverage=dict(scans=0,missing_control=0,missing_challenger=0,pending=0,unpriced=0,invalid=0)
    result=dict(start=start.isoformat(),end=end.isoformat(),coverage=coverage,groups={})
    if not (root/FILE).is_file():
        return result
    groups=defaultdict(lambda:defaultdict(list))
    with closing(read(root/FILE)) as db:
        rows=db.execute("""SELECT day,slot,candidates,baseline,challenger,scored FROM pairs
            WHERE day BETWEEN ? AND ? ORDER BY day,slot""",(result["start"],result["end"]))
        for day,slot,candidates,baseline,challenger,scored in rows:
            coverage["scans"]+=1
            key=(datetime.fromtimestamp(slot*300,timezone.utc).isoformat() if start==end else day)
            control=json.loads(baseline or "{}")
            shadow=json.loads(challenger or "{}")
            scores=json.loads(scored or "{}")
            for style,item in json.loads(candidates).items():
                if style not in STYLES or item.get("decision") not in ("include","skip"):
                    coverage["invalid"]+=1
                    continue
                if control.get(style) not in ("include","skip"):
                    coverage["missing_control"]+=1
                    continue
                if shadow.get(style) not in ("include","skip"):
                    coverage["missing_challenger"]+=1
                    continue
                if not scored:
                    coverage["pending"]+=1
                    continue
                if style not in scores:
                    coverage["unpriced"]+=1
                    continue
                row=scores[style]
                verdicts=[control[style]=="include",item["decision"]=="include",shadow[style]=="include"]
                if (not isinstance(row,list) or len(row)!=4 or type(row[0]) not in (int,float)
                        or not math.isfinite(row[0]) or any(type(v) is not bool for v in row[1:])
                        or row[1:]!=verdicts):
                    coverage["invalid"]+=1
                    continue
                for group in ("all",style):
                    groups[group][key].append((round(row[0]*100),row[2],row[1],row[3],True))
    for style,buckets in groups.items():
        summary=dict(matched=sum(map(len,buckets.values())))
        arms=("primary","control","challenger")
        for i,arm in enumerate(arms+("quant",) if quant else arms,1):
            total=wins=losses=flat=0
            points=[]
            for key,events in buckets.items():
                for event in events:
                    if not event[i]:
                        continue
                    cents=event[0]
                    total+=cents
                    wins+=cents>0
                    losses+=cents<0
                    flat+=cents==0
                points.append([key,total/100])
            n=wins+losses+flat
            summary[arm]=dict(trades=n,skips=summary["matched"]-n,wins=wins,losses=losses,
                              flat=flat,rate=wins/n if n else None,net=total/100,
                              average=round(total/100/n,2) if n else None,points=points)
        result["groups"][style]=summary
    return result
