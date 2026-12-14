"""Research-only scenario, retrieval and validation functions."""
from collections import Counter,defaultdict
from math import log,sqrt,isfinite
import re

from scipy.stats import binomtest

from app.analytics.pricing import black_scholes, implied_volatility
from app.data.option_identity import parse_option_symbol
from app.data.product_policy import get_product_policy
from app.expiration_time import _resolve_policy_expiration_timing

# Frozen family. A signal must be selected before reading its later mark.
RULES = {
    "high_probability":"Highest ranked with scan POP ≥ 75%",
    "short_duration":"Highest ranked with 1–7 DTE",
    "tight_quotes":"Highest ranked with combined width ≤ $0.10",
    "small_loss":"Highest ranked with modeled loss ≤ $250",
    "positive_ev":"Highest ranked with positive expected P/L",
    "liquid":"Highest ranked with displayed quantity ≥ 10",
}


def qualifies(row,rule):
    return {"high_probability":row["probability"]>=.75,
            "short_duration":1<=row["dte"]<=7,
            "tight_quotes":row["spread"]<=.10,
            "small_loss":row["loss"]<=250,
            "positive_ev":row["expectancy"]>0,
            "liquid":row["size"]>=10}[rule]


def evaluate(trials,rule,cost=0.):
    """One paired observation per decision, one sign per day for inference."""
    grouped = defaultdict(list)
    selected = matched = different = 0
    returns = []
    for trial in trials:
        row = next((r for r in trial["rows"] if qualifies(r,rule)),None)
        if not row:
            continue
        selected += 1
        rank = row["rank"]
        value = trial["marks"].get(str(rank))
        if value is None:
            continue
        adjusted = value-cost
        matched += 1
        returns.append(adjusted)
        base = trial["marks"].get("1")
        if base is not None and rank!=1:
            different += 1
            grouped[trial["day"]].append(adjusted-(base-cost))
    days = [sum(vals)/len(vals) for vals in grouped.values()]
    decisive = [v for v in days if abs(v)>1e-8]
    p = binomtest(sum(v>0 for v in decisive),len(decisive),.5,alternative="greater").pvalue if decisive else None
    return dict(selected=selected,matched=matched,positive=sum(v>0 for v in returns),
                mean=round(sum(returns)/matched,3) if matched else None,
                pairs=different,days=len(decisive),edge=round(sum(days)/len(days),4) if days else None,
                adjusted_p=min(1,p*len(RULES)) if p is not None else None)


def backtest(trials,cost=0.):
    if not isfinite(cost) or cost<0:
        raise ValueError("Invalid cost")
    days = sorted({x["day"] for x in trials})
    split = len(days)*4//5
    before = set(days[:split])
    training = [x for x in trials if x["day"] in before]
    test = [x for x in trials if x["day"] not in before]
    train = {k:evaluate(training,k,cost) for k in RULES}
    eligible = [k for k,v in train.items() if v["days"]>=10 and v["edge"]>0]
    best = max(eligible,key=lambda k:train[k]["edge"]) if eligible else None
    holdout = {k:evaluate(test,k,cost) for k in RULES}
    result = holdout.get(best)
    passed = bool(result and result["days"]>=10 and result["edge"]>0 and
                  result["mean"]>0 and result["adjusted_p"]<.05)
    return dict(days=len(days),train_days=split,test_days=len(days)-split,
                candidate=best,reviewable=passed,training=train,holdout=holdout,rules=RULES,cost=cost)


def vector(text):
    words = re.findall(r"[a-z0-9]+",text.lower())
    return dict(Counter(w for w in words if len(w)>1))


def retrieve(query,documents):
    """Sparse log-TF/IDF cosine search over locally persisted term vectors."""
    terms = vector(query)
    counts = Counter(w for _,_,v in documents for w in v)
    def unit(v):
        weighted = {w:(1+log(n))*(1+log((len(documents)+1)/(counts[w]+1))) for w,n in v.items()}
        norm = sqrt(sum(n*n for n in weighted.values())) or 1
        return {w:n/norm for w,n in weighted.items()}
    wanted = unit(terms)
    scored = []
    for key,summary,v in documents:
        x = unit(v)
        score = sum(weight*x.get(k,0.) for k,weight in wanted.items())
        if score>0:
            scored.append((score,key,summary))
    return [dict(id=k,text=t,score=round(s,3)) for s,k,t in sorted(scored,reverse=True)[:5]]


def shock(row,now,move,iv_points):
    """Instantaneous parallel shock to verified stock and standard option marks."""
    if row["signal"]=="unavailable" or row["until"]<=now.timestamp():
        raise ValueError("No fresh mark")
    spot = row["underlying"]["mark"]
    mark = row["contract"]["mark"]
    size = row["quantity"]
    if row["asset"] in ("ETF","EQUITY"):
        return size*mark*move
    option = parse_option_symbol(row["symbol"])
    if row["asset"]!="OPTION" or option.root!=row["root"] or row.get("multiplier")!=100:
        raise ValueError("Unverified terms")
    years = _resolve_policy_expiration_timing(get_product_policy(option.root),
        expiration=option.expiration,evaluated_at=now).time_to_expiry
    strike = float(option.strike)
    iv = implied_volatility(option.option_type,mark,spot,strike,years)
    if iv+iv_points<=0:
        raise ValueError("Invalid IV shock")
    new = black_scholes(option.option_type,spot*(1+move),strike,years,iv+iv_points).price
    return size*100*(new-mark)


def stress(state,now,move,iv):
    if state.get("state")!="open" or not state.get("rows"):
        return dict(status="Waiting for monitored regular-session holdings")
    positions = []
    missing = state.get("skipped",0)
    for row in state["rows"]:
        try:
            change = shock(row,now,move,iv)
            if not isfinite(change):
                raise ValueError()
            positions.append(dict(symbol=row["symbol"],change=round(change,2),
                                  recovery=round(max(0.,-row["pnl"]-change),2)))
        except (TypeError,KeyError,ArithmeticError,ValueError,RuntimeError):
            missing += 1
    positions.sort(key=lambda x:x["change"])
    return dict(status="Incomplete" if missing else "Complete",missing=missing,positions=positions,
                net=None if missing else round(sum(p["change"] for p in positions),2),
                until=min(r["until"] for r in state["rows"]))
