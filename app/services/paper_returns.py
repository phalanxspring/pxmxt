"""Read-only expiration study. Gross user reports never mix with simulations."""
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from math import isfinite
import sqlite3

from sqlalchemy import select, func

from app.database.models import ResearchSnapshot as Row
from app.market_calendar import MarketCalendar, get_market_session
from app.services.qqq_research import ROOT

CENT = Decimal("0.01")


def closes(root, start, end, now):
    result = {}
    for file, query, args in [
        ("historical-qqq-v1.sqlite","SELECT day,close FROM sessions WHERE symbol='QQQ' AND day BETWEEN ? AND ?",()),
        ("strike-v1.sqlite","SELECT day,price FROM closes WHERE day BETWEEN ? AND ? AND received<=?",(now.timestamp(),))
    ]:
        try:
            with closing(sqlite3.connect((root/file).as_uri()+"?mode=ro",uri=True,timeout=.4)) as db:
                for day, value in db.execute(query,(str(start),str(end),*args)):
                    if not isinstance(value,(int,float)) or not isfinite(value) or value<=0:
                        continue
                    price = Decimal(str(value))
                    result[day] = price if result.get(day,price)==price else None
        except sqlite3.Error:
            continue
    return result


def expiration_pnl(receipt, close):
    ticket = receipt["ticket"]
    quote = receipt["final_quote"]
    strategy = ticket["strategy"]
    if strategy not in {"bull_put","bear_put","bull_call","bear_call"}:
        raise ValueError
    sign = 1 if strategy.endswith("call") else -1
    quantity = ticket["quantity"]
    long,short,credit,fees = (Decimal(str(x)) for x in (
        quote["long_strike"],quote["short_strike"],receipt["fill_credit"],quote["opening_fees"]))
    if (type(quantity) is not int or not 1<=quantity<=10 or fees<0 or min(long,short)<=0
            or long==short or (long<short)!=strategy.startswith("bull")
            or not all(v.is_finite() for v in (long,short,credit,fees,close))):
        raise ValueError
    intrinsic = max(0,sign*(close-long))-max(0,sign*(close-short))
    return ((credit+intrinsic)*100*quantity-fees).quantize(CENT)


def report(db,owner,start,end,now,root=ROOT):
    prices = closes(root,start,end,now)
    daily = defaultdict(lambda:[Decimal(0),Decimal(0),0,0])
    metrics = {k:dict(count=0,wins=0,losses=0,flat=0,average=None) for k in ("simulated","manual")}
    missing = 0
    reports = select(Row.series, Row.payload, func.row_number().over(
        partition_by=Row.series,order_by=Row.observed_at.desc()).label("seq")
    ).where(Row.kind=="paper_outcome",Row.owner==owner,Row.observed_at<=now).subquery()
    query = select(Row.payload,reports.c.payload).outerjoin(reports,
        (reports.c.series==Row.series)&(reports.c.seq==1)).where(
        Row.owner==owner,Row.kind=="paper_order",Row.observed_at<=now,
        Row.payload["state"].as_string().in_(("manual_fill","simulated_fill")),
        Row.payload["ticket"]["expiration"].as_string().between(str(start),str(end)))
    for row,outcome in db.execute(query.execution_options(yield_per=100)):
        ticket = row["ticket"]
        day = ticket["expiration"]
        try:
            if row["state"]=="manual_fill":
                if not outcome or outcome.get("result") not in ("max_profit","max_loss"):
                    missing+=1
                    continue
                amount=Decimal(str(outcome["gross_pnl"])).quantize(CENT)
                if not amount.is_finite():
                    raise ValueError
                kind=1
            else:
                session=get_market_session(MarketCalendar.NYSE,date.fromisoformat(day))
                if (ticket["symbol"]!="QQQ" or not prices.get(day) or not session
                        or session.market_close>now or datetime.fromisoformat(row["processed_at"])>=session.market_close):
                    missing+=1
                    continue
                amount=expiration_pnl(row,prices[day])
                kind=0
            metric=metrics[("simulated","manual")[kind]]
            metric["count"]+=1
            metric["wins" if amount>0 else "losses" if amount<0 else "flat"]+=1
            daily[day][kind]+=amount
            daily[day][kind+2]+=1
        except (KeyError,TypeError,ValueError,InvalidOperation):
            missing+=1
    modeled=reported=Decimal(0)
    series=[]
    for day,(a,b,n,m) in sorted(daily.items()):
        modeled+=a
        reported+=b
        series.append(dict(day=day,simulated=float(a) if n else None,manual=float(b) if m else None,
                           simulated_total=float(modeled) if metrics["simulated"]["count"] else None,
                           manual_total=float(reported) if metrics["manual"]["count"] else None,simulated_count=n,manual_count=m))
    for kind,total in (("simulated",modeled),("manual",reported)):
        m=metrics[kind]
        if m["count"]:
            m["average"]=float((total/m["count"]).quantize(CENT))
    return dict(metrics=metrics,start=str(start),end=str(end),as_of=now.isoformat(),unresolved=missing,days=series,
                simulated=float(modeled) if any(d["simulated_count"] for d in series) else None,
                manual=float(reported) if any(d["manual_count"] for d in series) else None)
