"""Historical QQQ chain adapters and independent replay of frozen forecasts."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timedelta
import gzip
import json
import sqlite3

from app.analytics.replay import Costs, Forecast, replay
from app.data.options import OptionChain
from app.market_time import exchange_date

COSTS = Costs(fee_per_contract_per_side=.65,slippage_per_share_per_side=.01)


def parse(data):
    chain = OptionChain.model_validate(data["chain"])
    at = datetime.fromisoformat(data["at"])
    if (chain.underlying_symbol!="QQQ" or at.utcoffset() is None or chain.as_of>at
            or any(q.quote_timestamp>at for q in chain.contracts)
            or any(o.observed_at>at for o in chain.underlying_observations)):
        raise ValueError("Invalid chain evidence")
    if len(data["forecasts"])>25:
        raise ValueError("Too many decisions")
    return at,chain,data["forecasts"]


def import_jsonl(path):
    """Provider interface: chronological UTF-8 archived chain/forecast records."""
    previous = None
    with path.open("rb") as f:
        while raw:=f.readline(8000001):
            if len(raw)>8000000:
                raise ValueError("Oversized snapshot")
            record = parse(json.loads(raw))
            if previous is not None and record[0]<=previous:
                raise ValueError("Unordered snapshots")
            previous = record[0]
            yield record


def samples(root,day):
    path = root/"samples.sqlite"
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=.3)) as db:
        for data, in db.execute("""SELECT payload FROM samples WHERE substr(attempted,1,10)=?
                AND payload IS NOT NULL ORDER BY slot""",(day,)):
            yield parse(json.loads(gzip.decompress(data)))


def replay_day(records):
    slots = {}
    for at,chain,rows in records:
        key = int(at.timestamp())//300
        if key in slots:
            raise ValueError("Duplicate snapshot")
        slots[key] = (at,chain,rows)
    results = defaultdict(Counter)
    skipped = Counter()
    for slot,(entry,first,rows) in slots.items():
        for horizon in (5,15,30):
            exit_at,last,_ = slots.get(slot+horizon//5,(entry+timedelta(minutes=horizon),None,()))
            if (exchange_date(entry)!=exchange_date(exit_at) or
                    abs((exit_at-entry).total_seconds()-60*horizon)>30):
                last = None
            for r in rows:
                symbols = {x["side"]:x["id"] for x in r["legs"]}
                if len(symbols)!=len(r["legs"]) or not symbols.keys()<={1,-1}:
                    raise ValueError("Invalid leg sides")
                forecast = Forecast(strategy=r["strategy"],long_symbol=symbols.get(1),
                    short_symbol=symbols.get(-1),quantity=1,entry=entry,exit=exit_at,
                    pop=r["net_pop"],expected_net_pnl=r["expected_net_pnl"],regime="archived")
                outcome = replay(forecast,first,last,COSTS)
                c = results[r["strategy"],horizon]
                c["tested"]+=1
                if outcome.pnl is None:
                    skipped[outcome.excluded]+=1
                else:
                    c["matched"]+=1
                    c["wins"]+=int(outcome.pnl>0)
                    c["gross_after_costs"]+=outcome.pnl
    return dict(groups=[dict(strategy=s,minutes=h,**v) for (s,h),v in results.items()],
                skipped=dict(skipped),samples=len(slots))
