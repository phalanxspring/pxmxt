"""Private session snapshots built entirely from local records."""
from collections import Counter,defaultdict
from contextlib import closing
from datetime import date,datetime,timedelta,timezone
import json
import math
import os
import sqlite3
from statistics import median

from app.market_calendar import get_market_session,MarketCalendar
from app.market_time import exchange_date
from app.services import session_paper as paper,flow_pairs,managed_study,managed_status
from app.services.exit_study import read
from app.services.qqq_history import encode

FILE="closing-reports-v1.sqlite"
AI="ai-research.sqlite"


def recommendations(root,session):
    day=str(session.session_date)
    start,end=session.market_open.timestamp(),session.market_close.timestamp()
    brief=None
    counts=Counter()
    scores=defaultdict(list)
    if (root/AI).is_file():
        with closing(read(root/AI)) as db:
            row=db.execute("SELECT body FROM reports WHERE id=? AND kind='close'",("close-"+day,)).fetchone()
            if row:
                b=json.loads(row[0])
                brief={k:b.get(k) for k in ("theme","regime","model","prompt_version")}
            for slot,created,raw,net,base,scored in db.execute("""SELECT slot,created,body,outcome,baseline,scored
                    FROM reports WHERE kind='review' AND created>=? AND created<?""",(start,end)):
                item=json.loads(raw)
                if not str(item.get("model","")).lower().startswith("qwen") or item.get("retrospective"):
                    continue
                counts["reviews"]+=1
                pick=item["pick"]
                if not pick:
                    counts["abstained"]+=1
                    continue
                strategy=next((x["strategy"] for x in item["rows"] if x["rank"]==pick),None)
                if (not strategy or scored is None or not created<scored<=end
                        or not start<=slot*300<end or int(scored)//300!=slot+1
                        or net is None or base is None or not math.isfinite(net) or not math.isfinite(base)):
                    counts["unmatched"]+=1
                    continue
                for group in ("all",strategy):
                    scores[group].append((net,base,pick!=1))
    groups={}
    for key,values in scores.items():
        groups[key]=dict(n=len(values),positive=sum(v>0 for v,_,_ in values),
                         changed=sum(diff for _,_,diff in values),
                         better=sum(diff and v>b for v,b,diff in values),
                         worse=sum(diff and v<b for v,b,diff in values),
                         qwen=round(sum(v for v,_,_ in values),4),
                         first=round(sum(b for _,b,_ in values),4))
    return dict(brief=brief,reviews=counts["reviews"],abstained=counts["abstained"],
                unmatched=counts["unmatched"],groups=groups)


def execution(trades):
    closed=[x for x in trades if x["closed"] is not None]
    def latency(side):
        values=sorted(round(x["execution"][side+"_delay"]*1000) for x in closed
                      if x["execution"][side+"_delay"] is not None)
        if values:
            return [len(values),median(values),values[math.ceil(.95*len(values))-1],values[-1]]
    fees=sum(1.30*len(x["legs"]) for x in closed)
    costs=sum(x["fees"] for x in closed)
    return dict(closed=len(closed),entry=latency("entry"),exit=latency("exit"),
                commissions=round(fees,2),slippage=round(costs-fees,2),
                gross=round(sum(x["net"] for x in closed)+costs,2),
                erased=sum(x["net"]<=0<x["net"]+x["fees"] for x in closed),
                sources=dict(Counter(x["execution"]["entry_source"] or "unknown" for x in closed)))


def build(root,session,now):
    day=session.session_date
    result=dict(day=str(day),saved=now.timestamp(),rebuilt=exchange_date(now)!=day,
                recommendations=recommendations(root,session),paper=None,managed=None,
                readiness=None,fixed=None)
    p=paper.report(root,str(day),exact=True)
    if p["day"]==str(day):
        result["paper"]=dict(scans=p["scans"],net=p["net"],execution=execution(p["trades"]),
            rows=[x for x in p["rows"] if x["eligible"] or x["entries"] or x["missed"] or x["pending"]])
    paired=flow_pairs.comparison_period(root,day,day)
    if paired["coverage"]["scans"]:
        for group in paired["groups"].values():
            for arm in managed_study.ARMS:
                group[arm].pop("points",None)
        result["fixed"]=paired
    study=managed_study.report(root,day,day)
    if study and study["groups"]:
        result["managed"]=study["groups"]
        result["learning"]=study["latest"]
    if (root/paper.STUDY).is_file() and not result["rebuilt"]:
        ready=managed_status.status(root,now)
        for portfolio in ready["portfolios"]:
            portfolio.pop("groups")
        result["readiness"]=ready
    return result


def first_day(root):
    days=[]
    for name,query in ((AI,"SELECT min(substr(id,7)) FROM reports WHERE kind='close'"),
                       (AI,"SELECT date(min(created),'unixepoch') FROM reports WHERE kind='review'"),
                       ("samples.sqlite","SELECT date(min(slot)*300,'unixepoch') FROM samples"),
                       (paper.FILE,"SELECT min(day) FROM scans"),
                       (flow_pairs.FILE,"SELECT min(day) FROM pairs"),
                       (paper.STUDY,"SELECT min(day) FROM cases")):
        if (root/name).is_file():
            with closing(read(root/name)) as db:
                value=db.execute(query).fetchone()[0]
                if value:
                    days.append(date.fromisoformat(value))
    return min(days) if days else None


def step(root,now):
    first=first_day(root)
    if not first:
        return 300
    path=root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    with closing(sqlite3.connect(path,timeout=1)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS archive(day TEXT PRIMARY KEY,body TEXT,trend TEXT)")
        done={d for d, in db.execute("SELECT day FROM archive")}
        day=exchange_date(now)
        while day>=first:
            if str(day) not in done:
                session=get_market_session(MarketCalendar.NYSE,day)
                if session and now>=session.market_close+timedelta(minutes=45):
                    item=build(root,session,now)
                    trend=item["recommendations"]["groups"].get("all")
                    with db:
                        db.execute("INSERT OR IGNORE INTO archive VALUES(?,?,?)",
                                   (str(day),encode(item),encode(trend)))
                    return 2
            day-=timedelta(days=1)
    return 60


def report(root,day=None):
    result=dict(days=[],selected=None,trend=[])
    if not (root/FILE).is_file():
        return result
    with closing(read(root/FILE)) as db:
        db.execute("BEGIN")
        result["days"]=[d for d, in db.execute("SELECT day FROM archive ORDER BY day DESC")]
        if not result["days"]:
            return result
        selected=str(day) if day else result["days"][0]
        row=db.execute("SELECT body FROM archive WHERE day=?",(selected,)).fetchone()
        if row:
            result["selected"]=json.loads(row[0])
            result["trend"]=[dict(day=d,score=json.loads(t)) for d,t in db.execute(
                "SELECT day,trend FROM archive WHERE day<=? ORDER BY day DESC LIMIT 120",(selected,))][::-1]
    return result
