"""Operator-queued owner statements. Never a broker settlement or a model label."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
import os
import re
from tempfile import NamedTemporaryFile

from app.market_time import EXCHANGE_TIMEZONE
from app.services import ticket_broker as broker


def path_for(owner, binding):
    if not all(re.fullmatch("[a-f0-9]{64}", x) for x in (owner, binding)):
        raise ValueError("Invalid owner or selection")
    return broker.HOME / ("reported-" + broker.binding(owner, binding) + ".json")


def read(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return {"records": []}


def save(path, data):
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        json.dump(data, tmp, allow_nan=False)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


def queue(owner, binding, symbol, now):
    """Local operator only. Requires explicit owner report and authorization."""
    if not broker.authorized(owner) or not re.fullmatch("[A-Z]{1,6}", symbol):
        raise PermissionError()
    path = path_for(owner, binding)
    data = read(path)
    if data.get("pending"):
        raise ValueError("Request already queued")
    data["pending"] = dict(symbol=symbol, requested=now.timestamp())
    save(path, data)


def match(rows, request):
    local = datetime.fromtimestamp(request["requested"], EXCHANGE_TIMEZONE)
    # Conservative end-of-day guard, independent of quote availability.
    latest = local.date() if local.hour >= 18 else local.date()-timedelta(days=1)
    groups = defaultdict(list)
    for row in rows:
        if (row["asset"] == "OPTION" and row["root"] == request["symbol"]
                and row["metrics"]["kind"] == "call" and row["expiry"] <= latest.isoformat()):
            groups[row["expiry"]].append(row)
    matches = []
    for expiry, legs in groups.items():
        if len(legs) > 2:
            return None
        if len(legs) != 2:
            continue
        low, high = sorted(legs, key=lambda leg: leg["strike"])
        if (0 < low["strike"] < high["strike"] and low["quantity"] < 0
                and high["quantity"] == -low["quantity"] and float(high["quantity"]).is_integer()):
            matches.append(dict(symbol=request["symbol"], strategy="bear_call", expiry=expiry,
                                short=low["symbol"], long=high["symbol"], quantity=high["quantity"],
                                requested=request["requested"], outcome="expired_worthless",
                                source="user_reported"))
    return matches[0] if len(matches) == 1 else None


def observe(owner, binding, report):
    """Consume once on the next successful position snapshot. Never remove broker rows."""
    path = path_for(owner, binding)
    data = read(path)
    pending = data.get("pending")
    if pending and report["at"] >= pending["requested"]:
        data.pop("pending")
        record = None
        if report["at"]-pending["requested"] > 900:
            status = "timed_out"
        elif report["skipped"]:
            status = "incomplete"
        else:
            record = match(report["rows"], pending)
            status = "matched" if record else "no_unique_match"
        if record:
            if not any((x["long"], x["short"]) == (record["long"], record["short"])
                       for x in data["records"]):
                data["records"].append(dict(record, observed=report["at"]))
        data["status"] = status
        save(path, data)
    for row in report["rows"]:
        for item in data["records"]:
            if ((row["symbol"] == item["short"] and row["quantity"] == -item["quantity"])
                    or (row["symbol"] == item["long"] and row["quantity"] == item["quantity"])):
                row["reported_expiry"] = True
                break


def history(monitor, owner):
    if monitor.owner != owner or not monitor.selection:
        return {"records": []}
    return {"records": read(path_for(owner, monitor.selection["binding"]))["records"][::-1]}
