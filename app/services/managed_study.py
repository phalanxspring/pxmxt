"""Isolated synchronized QQQ paper arms. No broker or account interface."""
from contextlib import closing
import json
import math
import sqlite3

from app.services import session_paper as paper, session_risk
from app.services.exit_study import read
from app.services.qqq_history import encode, FILE as HISTORY

ARMS=("primary","control","challenger")
MIN_TRADES,MIN_DAYS,WINDOW=5,3,40
GUIDE=(" matched_prior compares Primary, Control and Challenger managed QQQ simulations "
       "by strategy, regime, session third, modeled POP decile and risk band. Apply only "
       "to listed ranks when present. Use net results, losses and downside to break close "
       "ties or skip fragile entries. Missing portfolios are unknown. Samples are selected "
       "and overlap across portfolios and other history. Do not add counts, treat agreement "
       "as independent votes, infer causation, subtract costs again or modify POP, EV or risk gates. ")


def signature(session,slot,x):
    start=session.market_open.timestamp()
    phase=int(3*(slot*300-start)/(session.market_close.timestamp()-start))
    return (phase,int(x["pop"]*10),int(x["risk"]//100))


def outcomes(db,day,match=None):
    # Legacy rows use one common signature. Ranked menus can select different risk bands.
    criteria=" AND regime=? AND style=? AND signature=?" if match else ""
    return db.execute("""WITH resolved AS (
        SELECT t.symbol AS arm,c.day,c.slot,t.net,c.style,c.regime,
               CASE WHEN json_type(c.signature)='object'
                    THEN json_extract(c.signature,'$.'||t.symbol) ELSE c.signature END AS signature
        FROM cases c JOIN trials t ON t.slot=c.slot AND t.style=c.style AND t.day=c.day
        WHERE c.day<? AND t.closed IS NOT NULL AND t.reason IN
        ('profit target','protective stop','session close') AND t.net IS NOT NULL
        AND t.symbol IN ('primary','control','challenger'))
        SELECT arm,day,slot,net,style,regime,signature FROM (
            SELECT *,row_number() OVER (PARTITION BY arm,style,regime,signature
                                        ORDER BY slot DESC) AS seq FROM resolved WHERE 1=1""" + criteria +
        ") WHERE seq<=? ORDER BY slot DESC",(str(day),*(match or ()),WINDOW))


def profile(db,day,regime,style,key):
    rows=list(outcomes(db,day,(regime,style,encode(key))))
    portfolios={}
    slots=set()
    for name in ARMS:
        sample=[(d,s,v) for arm,d,s,v,*_ in rows if arm==name and math.isfinite(v)]
        days=len({d for d,_,_ in sample})
        if len(sample)<MIN_TRADES or days<MIN_DAYS:
            continue
        slots.update(s for _,s,_ in sample)
        values=[v for _,_,v in sample]
        portfolios[name]=dict(days=days,trades=len(values),wins=sum(v>0 for v in values),
                              losses=sum(v<0 for v in values),mean_net=round(sum(values)/len(values),2),
                              worst=min(values))
    if portfolios:
        return dict(regime=regime,distinct_slots=len(slots),portfolios=portfolios)


def retrieve(root,session,slot,best):
    day=session.session_date
    if not best:
        return "unknown",{}
    try:
        prior=session_risk.previous(day)
        with closing(read(root/HISTORY)) as db:
            close=db.execute("SELECT close FROM sessions WHERE symbol='QQQ' AND day=?",
                             (str(prior),)).fetchone()
        if not close or not close[0] or close[0]<=0:
            return "unknown",{}
        move=100*(next(iter(best.values()))["spot"]/close[0]-1)
        regime={0:"flat",1:"up",2:"strong up",-2:"strong down",-1:"down"}[session_risk.bucket(move)]
    except (OSError,sqlite3.Error,KeyError,TypeError,ArithmeticError,ValueError):
        return "unknown",{}
    memory={}
    if (root/paper.STUDY).is_file():
        try:
            with closing(read(root/paper.STUDY)) as db:
                db.execute("BEGIN")
                for index,x in best.items():
                    item=profile(db,day,regime,x["strategy"],signature(session,slot,x))
                    if item:
                        memory[index]=item
        except (OSError,sqlite3.Error,KeyError,TypeError,ValueError,ArithmeticError):
            return regime,{}
    return regime,memory


def discovery(root,at,spot,details,rows):
    if not (root/paper.STUDY).is_file():
        return []
    session=paper.session_at(at.timestamp())
    if not session:
        return []
    slot=int(at.timestamp())//300
    unique={}
    ranks={}
    for detail,row in zip(details,rows):
        if str(detail.get("expiry"))!=str(session.session_date):
            continue
        x=dict(strategy=row.strategy,spot=spot,pop=row.net_pop,risk=row.maximum_loss)
        key=(row.strategy,signature(session,slot,x))
        ranks.setdefault(key,[]).append(row.rank)
        unique[key]=x
    _,history=retrieve(root,session,slot,unique)
    return [dict(item,strategy=k[0],ranks=ranks[k]) for k,item in history.items()]


def start(root,session,slot,best,answers,regime,now,memory,*,menu=None,choices=None,metrics=None):
    if (not (root/"enabled").is_file() or (root/"pause-auto-paper").exists()
            or (root/"pause-ai").exists() or int(now)//300!=slot):
        return
    day=str(session.session_date)
    end=session.market_close.timestamp()
    with closing(paper.ledger(root,paper.STUDY)) as db,db:
        db.execute("""CREATE TABLE IF NOT EXISTS cases(slot INTEGER,day TEXT,style TEXT,
            regime TEXT,signature TEXT,memory TEXT,states TEXT,PRIMARY KEY(slot,style))""")
        db.execute("CREATE INDEX IF NOT EXISTS similar ON cases(style,regime,signature,day)")
        db.execute("BEGIN IMMEDIATE")
        names=set(paper.names_for(db,day))
        for style,x in best.items():
            if db.execute("SELECT 1 FROM cases WHERE slot=? AND style=?",(slot,style)).fetchone():
                continue
            ranked=menu is not None
            if ranked:
                picks={arm:choices[arm].get(style) for arm in ARMS}
                if any(i is not None and (type(i) is not int or not 0<=i<=len(menu[style]))
                       for i in picks.values()):
                    raise ValueError("Invalid managed choice")
                evidence=dict(version=2,picks=picks,options=metrics[style])
                keys={arm:signature(session,slot,menu[style][i-1]) for arm,i in picks.items() if i}
            else:
                decisions=[a.get(style) for a in answers]
                if len(decisions)!=3 or any(v not in ("include","skip") for v in decisions):
                    continue
                picks={arm:int(v=="include") for arm,v in zip(ARMS,decisions)}
                evidence=memory.get(style)
                keys=signature(session,slot,x)
            states={}
            # Rotate first access to the shared ten-leg reserve by scan.
            order=ARMS[slot%3:]+ARMS[:slot%3] if ranked else ARMS
            for arm in order:
                index=picks[arm]
                if index is None:
                    states[arm]="no review"
                    continue
                if ranked:
                    x=menu[style][max(0,index-1)]
                legs={n for n,_ in x["legs"]}
                choice="include" if index else "skip"
                state=choice
                if now>=end-1200 or not 0<=now-x["oldest"]<=15:
                    state="expired"
                elif db.execute("""SELECT 1 FROM trials WHERE symbol=? AND style=? AND reason IS NULL
                    UNION ALL SELECT 1 FROM signals WHERE symbol=? AND style=? AND state='pending'""",
                    (arm,style,arm,style)).fetchone():
                    state="busy"
                elif choice=="include":
                    # Reserve 22 slots for both regular portfolios (2 x 11 possible legs).
                    if len(names|legs)>10:
                        state="capacity"
                    else:
                        db.execute("INSERT INTO signals VALUES(?,?,?,?,?,?,'pending')",
                                   (day,arm,style,slot,now,encode(dict(x,managed_pick=index) if ranked else x)))
                        names.update(legs)
                states[arm]=state
            db.execute("INSERT INTO cases VALUES(?,?,?,?,?,?,?)",
                       (slot,day,style,regime,encode(keys),encode(evidence),encode(states)))


def observations(db,start,end):
    events=[]
    for slot,day,style,regime,states,memory in db.execute(
            "SELECT slot,day,style,regime,states,memory FROM cases WHERE day BETWEEN ? AND ? ORDER BY slot",
            (str(start),str(end))):
        info=json.loads(memory or "null") or {}
        ranked=info.get("version")==2
        events.append(dict(slot=slot,day=day,style=style,regime=regime,states=json.loads(states),
                           picks=info.get("picks") if ranked else None,
                           memory=any("prior_primary" in o for o in info["options"]) if ranked else bool(info),
                           net={},exits={}))
    lookup={(x["slot"],x["style"]):x for x in events}
    for slot,style,arm,state,net,closed,reason in db.execute("""SELECT s.slot,s.style,s.symbol,
            s.state,t.net,t.closed,t.reason FROM signals s LEFT JOIN trials t
            ON s.symbol=t.symbol AND s.style=t.style AND s.slot=t.slot WHERE s.day BETWEEN ? AND ?""",
            (str(start),str(end))):
        x=lookup.get((slot,style))
        if x:
            if closed is not None and net is not None and reason!="unresolved":
                x["states"][arm]="closed"
                x["net"][arm]=net
                x["exits"][arm]=reason
            else:
                x["states"][arm]=reason or ("open" if state=="entered" else state)
    return events


def report(root,start,end):
    from app.analytics.managed_learning import summarize
    if not (root/paper.STUDY).is_file():
        return None
    with closing(read(root/paper.STUDY)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='cases'").fetchone():
            return None
        groups=summarize(observations(db,start,end),ARMS)
        latest=None
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='learning'").fetchone():
            row=db.execute("SELECT day,body FROM learning WHERE day<=? ORDER BY day DESC LIMIT 1",
                           (str(end),)).fetchone()
            if row:
                latest=dict(day=row[0],models=json.loads(row[1]))
        return dict(groups=groups,latest=latest)


def step(root,now):
    """Freeze one shadow evaluation per completed session without affecting decisions."""
    from app.analytics.managed_learning import summarize
    from app.market_time import exchange_date
    from app.market_calendar import MarketCalendar,get_market_session
    if not (root/paper.STUDY).is_file():
        return 300
    today=exchange_date(now)
    session=get_market_session(MarketCalendar.NYSE,today)
    if session and session.market_open<=now<session.market_close:
        return 300
    with closing(paper.ledger(root,paper.STUDY)) as db,db:
        db.execute("""CREATE TABLE IF NOT EXISTS learning(day TEXT PRIMARY KEY,body TEXT)""")
        days=db.execute("""SELECT DISTINCT day FROM cases WHERE day<=? AND day NOT IN
            (SELECT day FROM learning) ORDER BY day LIMIT 1""",(str(today),)).fetchone()
        if not days:
            return 600
        end=days[0]
        if end==str(today) and (not session or now<session.market_close):
            return 300
        if db.execute("""SELECT 1 FROM trials WHERE day<=? AND reason IS NULL
                  UNION ALL SELECT 1 FROM signals WHERE day<=? AND state='pending'""",(end,end)).fetchone():
            return 60
        start=db.execute("""SELECT min(day) FROM (SELECT DISTINCT day FROM cases
            WHERE day<=? ORDER BY day DESC LIMIT 120)""",(end,)).fetchone()[0]
        results=summarize(observations(db,start,end),ARMS)
        db.execute("INSERT OR IGNORE INTO learning VALUES(?,?)",
                   (end,encode({k:v["learning"] for k,v in results.items()})))
    return 30
