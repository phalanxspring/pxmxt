"""Owner-only QQQ entry research. Local archived quotes and verified closes only."""
from contextlib import closing
from datetime import date
import json
import os
import sqlite3

from app.analytics import entry_profit as study
from app.analytics.futures_replay import candidates
from app.analytics.spreads import STRATEGIES, analyze_spread
from app.market_calendar import MarketCalendar,get_market_session
from app.market_time import exchange_date
from app.services import history_options, paper_returns, qqq_history
from app.services.exit_study import read
from app.services.opportunity_input import prepare_opportunity_input
from app.services.opportunity_quality import OpportunityMarketDataQualityError

FILE="entry-profit-v1.sqlite"


def archived(day,records,price):
    session=get_market_session(MarketCalendar.NYSE,date.fromisoformat(day))
    slots={}
    for at,chain,rows in records:
        slot=int(at.timestamp())//300
        if slot%3:
            continue
        if (not session or not session.market_open<=at<session.market_close or
                chain.underlying_symbol!="QQQ" or slot in slots):
            raise ValueError("Invalid archived entry")
        slots[slot]=[]
        try:
            book=prepare_opportunity_input(chain,evaluated_at=at).chain
        except OpportunityMarketDataQualityError:
            continue
        quotes={q.contract.contract_symbol:q for q in book.contracts}
        if len(quotes)!=len(book.contracts):
            raise ValueError("Duplicate contract")
        ranks={x["rank"] for x in candidates(rows)}
        for row in rows:
            strategy=row["strategy"]
            if row["rank"] not in ranks or strategy not in STRATEGIES or len(row["legs"])!=2:
                continue
            legs={x["side"]:quotes.get(x["id"]) for x in row["legs"]}
            buy,sell=legs.get(1),legs.get(-1)
            if not buy or not sell or min(buy.ask_size,sell.bid_size)<1 or sell.bid<=.01 or buy.ask<=0:
                continue
            a,b=buy.contract,sell.contract
            if any(c.underlying_symbol!="QQQ" or str(c.expiration)!=day or c.multiplier!=100
                   or c.option_type!=STRATEGIES[strategy]["option_type"] for c in (a,b)):
                continue
            if (chain.underlying_price-b.strike)*(1 if b.option_type=="call" else -1)>0:
                continue
            analysis=analyze_spread(strategy,a.strike,b.strike,buy.ask,sell.bid)
            terms=study.evaluate(analysis.max_profit,analysis.max_loss,
                                 row["expected_net_pnl"]+row["commission"],1,row["commission"])
            if terms["gain"]<=0 or terms["risk"]>500:
                continue
            pnl=round(analysis.expiration_pnl(float(price))-terms["cost"],2)
            slots[slot].append(dict(rank=row["rank"],id=[strategy,a.contract_symbol,b.contract_symbol],
                terms=terms,pnl=pnl,bucket=study.bucket(strategy,row["net_pop"],terms["ratio"])))
    return [slots[k] for k in sorted(slots) if slots[k]]


def step(root,now):
    end=qqq_history.target(now)
    if not end or not (root/"samples.sqlite").exists():
        return 300
    with closing(read(root/"samples.sqlite")) as src:
        dates=src.execute("""SELECT substr(attempted,1,10),count(*),max(slot)
            FROM samples WHERE payload IS NOT NULL AND substr(attempted,1,10)<=?
            GROUP BY 1 ORDER BY 1 DESC LIMIT 190""",(str(end),)).fetchall()
    if not dates:
        return 900
    prices=paper_returns.closes(root,date.fromisoformat(dates[-1][0]),end,now)
    path=root/FILE
    os.close(os.open(path,os.O_CREAT|os.O_WRONLY,0o600))
    with closing(sqlite3.connect(path,timeout=2)) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS entries(day TEXT PRIMARY KEY,stamp TEXT,body TEXT);
            CREATE TABLE IF NOT EXISTS summary(id INTEGER PRIMARY KEY,day TEXT,version TEXT,
                report TEXT,profiles TEXT);
        """)
        stamps={day:f"{n}:{last}:{prices.get(day)}" for day,n,last in dates}
        version=qqq_history.encode(["daily-v1",stamps])
        if db.execute("SELECT 1 FROM summary WHERE id=1 AND version=?",(version,)).fetchone():
            return 900
        for day,stamp in stamps.items():
            if not prices.get(day) or db.execute("SELECT 1 FROM entries WHERE day=? AND stamp=?",
                                                 (day,stamp)).fetchone():
                continue
            try:
                value=archived(day,history_options.samples(root,day),prices[day])
            except (ValueError,KeyError,TypeError,ArithmeticError,OSError,EOFError):
                value=None
            with db:
                db.execute("INSERT OR REPLACE INTO entries VALUES(?,?,?)",(day,stamp,qqq_history.encode(value)))
            return 2
        sessions={}
        invalid=0
        for day,stamp,raw in db.execute("SELECT day,stamp,body FROM entries"):
            if stamps.get(day)!=stamp or not prices.get(day):
                continue
            rows=json.loads(raw)
            if rows is None:
                invalid+=1
                continue
            sessions[day]=rows
        report,profiles=study.compare(sessions)
        report["daily"]=study.daily_validation(sessions)
        report.update(start=dates[-1][0],end=dates[0][0],invalid=invalid,
                      unresolved=sum(not prices.get(d) for d in stamps))
        with db:
            db.execute("INSERT OR REPLACE INTO summary VALUES(1,?,?,?,?)",
                       (dates[0][0],version,qqq_history.encode(report),qqq_history.encode(profiles)))
    return 900


def load(root,before=None):
    try:
        with closing(read(root/FILE)) as db:
            row=db.execute("SELECT day,report,profiles FROM summary WHERE id=1").fetchone()
            if row and (before is None or row[0]<before):
                return json.loads(row[1] if before is None else row[2])
    except (OSError,sqlite3.Error,ValueError):
        pass
    return None


def attach(root,details,result,params):
    day=str(exchange_date(result.evaluated_at))
    profiles=load(root,day) or {}
    for dest,item in zip(details,result.opportunities,strict=True):
        leg=getattr(item,"opportunity",None)
        window=dest.get("entry_window")
        if not leg or not window or leg.strategy not in STRATEGIES or leg.analysis.multiplier!=100:
            continue
        e=leg.economics
        terms=study.evaluate(e.gross_max_profit,e.gross_max_loss,leg.expected_gross_pnl,
                             leg.analysis.quantity,e.commission_cost,e.additional_cost)
        stats=None
        same_day=str(leg.expiration)==day
        if same_day:
            stats=profiles.get(study.bucket(leg.strategy,leg.net_probability_of_profit,terms["ratio"]))
        check=study.assess(terms,window["floor"],params.maximum_loss,stats)
        check["same_day"]=same_day
        window["profitability"]=check


def brief(item):
    p=(item.get("entry_window") or {}).get("profitability")
    if not p:
        return None
    h=p["history"]
    return [round(p["ratio"],4),p["ev"],p["risk"],p["reason"],
            round(h["failure"],4) if h and h["ready"] else None,p["empirical"]]
