"""Owner-scoped Discovery samples. No order, account or provider dependencies."""
from datetime import datetime, timedelta
from math import floor, isfinite

from app.database.repositories.research import record, snapshots

KIND = "discovery_sample"
HORIZON = timedelta(minutes=5)
GRACE = timedelta(seconds=90)


def sample(session, owner, symbol, at, stale, evidence, details, review, quantity):
    """Record at most one observation per minute per symbol, fewer overnight."""
    latest = session.scalar(snapshots(owner, KIND, symbol, at).limit(1))
    if latest and stale == latest.payload["stale"]:
        interval = timedelta(minutes=30 if stale else 1)
        if at - latest.observed_at < interval:
            return
    rows = []
    for row, detail in zip(evidence, details, strict=True):
        plot = detail.get("plot")
        rows.append(dict(**row.model_dump(mode="json"), expiry=detail["expiry"],
                         entry=plot and plot["entry"], mark=plot and plot["mark"],
                         observed=plot and plot["observed"]))
    pick = None
    if review and not review.get("withheld") and review["source"] == "qwen" and len(review["ranks"]) == 2:
        a, b = review["ranks"]
        focus = review["focus"]
        scale = 10000 if focus == "net_pop" else 100
        delta = floor(rows[a-1][focus]*scale+.5) - floor(rows[b-1][focus]*scale+.5)
        if (delta if focus != "maximum_loss" else -delta) > 0:
            pick = dict(rank=a, other=b, focus=focus, emphasis=review.get("emphasis"))
    return record(session, owner, KIND, symbol, at, dict(
        stale=stale, rows=rows, pick=pick, quantity=quantity,
        **({"support":review.get("support"),"withheld":review.get("withheld")}
           if review and "withheld" in review else {}),
        review_source="qwen" if review and review.get("source")=="qwen" else "fallback"))


def archive(*args):
    from app.database.connection import SessionLocal

    with SessionLocal.begin() as session:
        sample(session, *args)


def identity(row):
    return row["strategy"], tuple(row["contracts"]), row["expiry"]


def evaluate(samples, end, now, strategy, minimum, extra):
    """Chronological trials. Choose before checking exit availability."""
    history = []
    for i, item in enumerate(samples):
        at, data = item.observed_at, item.payload
        if at >= end:
            break
        pick = data["pick"]
        if strategy is None:
            if not pick:
                continue
            selected = data["rows"][pick["rank"]-1]
            other = data["rows"][pick["other"]-1]
        else:
            selected = next((r for r in data["rows"] if r["net_pop"] >= minimum and
                             strategy in ("all_strategies", r["strategy"])), None)
            if selected is None:
                continue
            other = None
        trial = dict(at=at, selected=selected, other=other, pick=pick if other else None,
                     quantity=data["quantity"], pnl=None, alternative=None,
                     status="pending" if now < at+HORIZON+GRACE else "unmatched")
        history.append(trial)
        if data["stale"]:
            trial["status"] = "stale"
            continue
        for j in range(i+1, len(samples)):
            later = samples[j]
            elapsed = later.observed_at - at
            if elapsed > HORIZON+GRACE:
                break
            if elapsed < HORIZON or later.payload["stale"] or later.payload["quantity"] != data["quantity"]:
                continue
            marks = {identity(r): r for r in later.payload["rows"]}

            def change(row):
                match = marks.get(identity(row))
                if (not match or match["mark"] is None or row["entry"] is None
                        or not match["observed"] or not row["observed"]
                        or datetime.fromisoformat(match["observed"]) <= datetime.fromisoformat(row["observed"])):
                    return None
                value = match["mark"] - row["entry"] - extra
                return round(value, 2) if isfinite(value) else None

            pnl = change(selected)
            if pnl is not None:
                trial.update(pnl=pnl, exit=later.observed_at, status="marked",
                             alternative=change(other) if other else None)
                break
    return history
