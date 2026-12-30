"""Read-only, single-session paper report. No deployment or policy exports."""
from collections import Counter
from contextlib import closing, nullcontext
from datetime import date, datetime, timedelta
from functools import lru_cache
import json
from pathlib import Path
import sys

from app.market_calendar import get_market_session, MarketCalendar
from review import qqq_edge as edge, qqq_seconds as seconds
from review.qqq_delay import receipt, replay


def eligible(day, now):
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware clock required")
    session = get_market_session(MarketCalendar.NYSE,day)
    if not session or now < session.market_close + timedelta(minutes=1):
        raise ValueError("Wait for a completed NYSE session and final recorder batch")
    return session


def summarize(group, archive):
    rows, verified, coverage = group
    report = dict(coverage=dict(coverage),closed=len(rows),
                  recorded_net=round(sum(r["net"] for r in rows),2) if rows else None,
                  recorded_wins=sum(r["net"]>0 for r in rows))
    if not archive:
        return dict(report,status="missing archive")
    detail = seconds.summarize(verified)
    valid = detail["seconds"].get("valid",0)
    for rule,stats in detail["rules"].items():
        stats["unpriced_at_1s"] = stats["triggered"]-(stats["by_delay"]["1"] or {}).get("n",0)
    return dict(report,**detail,excluded_receipts=len(rows)-len(verified),
                status="sampled" if valid else "no usable marks" if rows else "no closed trades")


def report(root,day):
    session = eligible(day,datetime.now(edge.ET))
    archive = (root/seconds.ARCHIVE).is_file()
    out = dict(day=str(day),close=session.market_close.isoformat(),archive=archive,portfolios={})
    with (closing(edge.read(root/seconds.ARCHIVE)) if archive else nullcontext()) as db:
        @lru_cache(maxsize=4096)
        def lookup(second):
            hit = db.execute("SELECT captured,body,missing FROM seconds WHERE at=?",(second,)).fetchone()
            if hit:
                return hit[0],json.loads(hit[1]),json.loads(hit[2])
        def quotes(second):
            hit = lookup(second)
            if not hit:
                return None
            at,books,missing = hit
            if not edge.finite(at) or not second<=at<second+1:
                return {}
            return {name:q for name,q in books.items() if name not in missing and
                    isinstance(q,list) and len(q)==5 and edge.finite(q[0]) and 0<=at-q[0]<1}

        for file,arms in ((edge.FILE,("QQQ","NDX")),(edge.STUDY,edge.ARMS)):
            op = file==edge.FILE
            if not (root/file).is_file():
                for label in (("operational",) if op else arms):
                    out["portfolios"][label] = {"status":"missing ledger"}
                continue
            groups,coverage = edge.load(root,file,arms,day,day)
            combined = [],[],Counter()
            breakdown = {}
            with closing(edge.read(root/file)) as ledger:
                for arm in arms:
                    signals = {(s,t):(at,x) for s,t,at,x in ledger.execute(
                        "SELECT style,slot,decided,terms FROM signals "
                        "WHERE symbol=? AND day=? AND state='entered'",(arm,str(day)))}
                    verified = []
                    for r in groups[arm] if archive else ():
                        try:
                            at,raw = signals[r["style"],r["slot"]]
                            if at<session.market_open.timestamp():
                                continue
                            receipt(r,at,json.loads(raw),root_symbol="NDXP" if arm=="NDX" else "QQQ")
                        except (KeyError,TypeError,ValueError,OverflowError):
                            continue
                        verified.append(seconds.simulate(r,lookup))
                    result = summarize((groups[arm],verified,coverage[arm]),archive)
                    if archive:
                        keyed = {(str(day),s,t):v for (s,t),v in signals.items()
                                 if edge.finite(v[0]) and v[0]>=session.market_open.timestamp()}
                        result["execution"] = replay(groups[arm],keyed,quotes,
                            root_symbol="NDXP" if arm=="NDX" else "QQQ")
                    if op:
                        combined[0].extend(groups[arm])
                        combined[1].extend(verified)
                        combined[2].update(coverage[arm])
                        breakdown[arm] = result
                    else:
                        out["portfolios"][arm] = result
            if op:
                out["portfolios"]["operational"] = dict(summarize(combined,archive),symbols=breakdown)
    return out


if __name__=="__main__":
    print(json.dumps(report(Path(sys.argv[1]),date.fromisoformat(sys.argv[2])),allow_nan=False,indent=2))
