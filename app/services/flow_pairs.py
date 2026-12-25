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
