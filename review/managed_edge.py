"""QQQ managed-exit experiments. Only the isolated worker imports this module."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from functools import lru_cache
import json
from math import ceil, log
from statistics import mean, median

import numpy as np

from app.analytics import desk_models
from app.analytics.expected_value import expected_call_intrinsic, expected_put_intrinsic
from app.analytics.session_paper import Contract, STYLES
from app.market_calendar import MarketCalendar, get_market_session
from app.services.paper_limits import side
from app.services.scan_evidence import FOLDER
from review import qqq_edge as edge, qqq_seconds, shadow_forward

FIRST = date(2026, 12, 31)
CAUSES = ("profit target", "protective stop", "session close")
FILTERS = ("managed", "passage", "friction", "smile", "veto", "exposure", "bayes", "tail", "joint")
MODELS = (*FILTERS, "stopping")
ARMS = ("operational", *edge.ARMS)


def money(x):
    return round(float(x), 2)


def outcome(r):
    x = r["x"]
    cause = x.get("exit_signal")
    if r["net"] is None or cause not in CAUSES:
        return None
    if cause == CAUSES[0] and x["trigger_net"] < x["target"]:
        return None
    if cause == CAUSES[1] and x["trigger_net"] > -x["stop"]:
        return None
    return dict(day=r["day"], style=r["style"], cause=cause, slot=r["slot"], elapsed=x["trigger"]-r["entered"],
                pnl=r["net"]/r["risk"], ratio=x["target"]/x["stop"],
                minutes=r["contract"]["minutes"], source=x["entry_source"],
                friction=(r["cost"]+x["entry_drift"]+x["exit_drift"])/r["legs"],
                delay=x["exit_delay"], hurt=x["exit_drift"]/r["legs"])


@lru_cache(maxsize=2)
def training(root, day):
    from review.shadow_engine import query, load_trials
    train = {a: [] for a in ARMS}
    invalid = Counter()
    for file, names in ((edge.FILE, ("QQQ",)), (edge.STUDY, edge.ARMS)):
        days = query(root/file, "SELECT DISTINCT day FROM trials WHERE day<? ORDER BY day DESC LIMIT 40",
                     (str(day),))
        for d, in reversed(days):
            s = get_market_session(MarketCalendar.NYSE, date.fromisoformat(d))
            if not s:
                continue
            groups, issues = load_trials(root, s, s.market_close.timestamp(), file, names)
            invalid.update(issues)
            for arm, rows in groups.items():
                for row in rows:
                    value = outcome(row)
                    if value:
                        train[arm].append(value)
                    else:
                        invalid[arm] += 1
    return train, dict(invalid)


def estimate(r, history):
    """Use only previous dates and the opening snapshot. Net marks include costs."""
    x = r["x"]
    local = [v for v in history if v["day"] < r["day"] and v["style"] == r["style"]]
    ratio = x["target"]/x["stop"]
    minutes = r["contract"]["minutes"]
    def distance(v):
        return abs(log(v["ratio"]/ratio))+abs(v["minutes"]-minutes)/120
    near = sorted(local, key=distance)[:60]
    n = len(near)
    days = len({v["day"] for v in near})
    if n < 10 or days < 3:
        return dict(n=n, days=days, ready=False)
    counts = Counter(v["cause"] for v in near)
    passage_curve = {}
    for seconds in (60,300,900,1800):
        by = Counter(v["cause"] for v in near if v["elapsed"] <= seconds)
        passage_curve[seconds] = {k:by[k]/n for k in CAUSES}
        passage_curve[seconds]["still_open"] = 1-sum(by.values())/n
    probs = {k:(counts[k]+1)/(n+3) for k in CAUSES}
    multiple = r["risk"]
    expected = multiple*mean(v["pnl"] for v in near)
    # Conditional payouts include overshoot and crossed spread costs. One prior per outcome.
    priors = dict(zip(CAUSES, (x["target"], -x["stop"], 0)))
    payouts = {k:(priors[k]+multiple*sum(v["pnl"] for v in near if v["cause"] == k))
               /(counts[k]+1) for k in CAUSES}
    barrier = sum(probs[k]*payouts[k] for k in CAUSES)
    source = [v for v in near if v["source"] == x["entry_source"]]
    cost = None
    if len(source) >= 10 and len({v["day"] for v in source}) >= 3:
        amounts = sorted(v["friction"] for v in source)
        # Incremental stress above historical average only. Do not charge fees twice.
        shock = (amounts[ceil(.90*len(amounts))-1]-mean(amounts))*r["legs"]
        cost = dict(n=len(source), median_per_leg=money(median(amounts)),
                    p90_per_leg=money(amounts[ceil(.90*len(amounts))-1]),
                    median_exit_seconds=round(median(v["delay"] for v in source),3),
                    stressed=money(expected-max(0, shock)))
    wins = [v["pnl"] for v in near if v["pnl"] > 0]
    losses = [v["pnl"] for v in near if v["pnl"] <= 0]
    posterior = (len(wins)+1)/(n+2)
    bayes = None
    if wins and losses:
        bayes = money(multiple*(posterior*mean(wins)+(1-posterior)*mean(losses)))
    return dict(n=n, days=days, ready=True, managed=money(expected), probabilities=probs,
                passage_curve=passage_curve, conditional_net={k:money(v) for k,v in payouts.items()}, passage=money(barrier),
                friction=cost, posterior=posterior, bayes=bayes)


@lru_cache(maxsize=96)
def curves(path, stamp, day, slot):
    if path.stat().st_size > 262144:
        raise ValueError
    doc = json.loads(path.read_bytes())
    at, spot = doc["at"], doc["spot"]
    if (doc["symbol"] != "QQQ" or doc["slot"] != slot or int(at//300) != slot
            or not 0 <= at-doc["spot_at"] <= 15 or not edge.finite(spot) or spot <= 0):
        raise ValueError
    quotes = defaultdict(dict)
    for raw in doc["contracts"]:
        q = Contract(**raw)
        if q.eligible("QQQ", date.fromisoformat(day), at) and abs(q.strike-spot) <= .03*spot:
            quotes[q.right][q.strike] = q.iv
    result = {}
    for kind, points in quotes.items():
        if len(points) < 7:
            continue
        strikes = sorted(points)
        u = np.log(np.array(strikes)/spot)
        design = np.stack([u**i for i in range(3)], axis=1)
        coefs, _, rank, _ = np.linalg.lstsq(design, [points[k] for k in strikes], rcond=None)
        if rank == 3:
            result[kind] = (min(strikes), max(strikes), coefs)
    return at, spot, result


def smile(root, r):
    path = root/FOLDER/f"{r['slot']}-QQQ.json"
    try:
        at, spot, fit = curves(path, path.stat().st_mtime_ns, r["day"], r["slot"])
        if not 0 <= r["entered"]-at <= 20 or spot != r["contract"]["spot"]:
            return None
        value = r["contract"]["cash"]
        for leg in r["contract"]["legs"]:
            low, high, coef = fit[leg["kind"]]
            k = leg["strike"]
            z = log(k/spot)
            iv = float(coef[0]+z*coef[1]+z*z*coef[2])
            if not low <= k <= high or not .001 <= iv <= 5:
                return None
            fn = expected_call_intrinsic if leg["kind"] == "call" else expected_put_intrinsic
            value += leg["units"]*fn(spot=spot,strike=k,volatility=iv,risk_free_rate=0,
                                      dividend_yield=0,time_to_expiry=r["contract"]["minutes"]/525600)
        cap = r["x"]["gain"]
        value = float(value)
        if edge.finite(value) and value >= -r["risk"]-.01 and (cap is None or value <= cap+.01):
            return money(value)
    except (OSError, ValueError, TypeError, ArithmeticError, KeyError, np.linalg.LinAlgError):
        pass
    return None


def scenario(r, bars, start):
    # Use the next full historical five-minute interval to avoid partial-bar lookahead.
    i = ceil((r["entered"]-start)/300)
    moves = [b[-1,4]/b[i,1] for b in bars if len(b)>i and b[0,0]<start]
    if len(moves) < 40:
        return None
    c = r["contract"]
    prices = c["spot"]*np.asarray(moves)
    net = desk_models.payoff(c["legs"], prices, c["cash"])-2*r["legs"]
    tail = np.sort(net)[:ceil(.05*len(net))]
    shock = desk_models.payoff(c["legs"], c["spot"]*np.array([.98,1.02]), c["cash"])-2*r["legs"]
    return dict(days=len(net), expected_shortfall=money(tail.mean()), jump=money(shock.min()),
                mean=money(net.mean()))


def predict(r, history, frame, iv, stress):
    stats = estimate(r, history)
    tests = {}
    if stats["ready"]:
        tests.update(managed=stats["managed"]>0, passage=stats["passage"]>0)
        if stats["friction"]:
            tests["friction"] = stats["friction"]["stressed"]>0
        if stats["bayes"] is not None:
            tests["bayes"] = stats["bayes"]>0
        if frame:
            aligned = frame["regime"].startswith("range") or side(r["style"]) == frame["direction"]
            tests["veto"] = bool(aligned and (frame["reversal"] or 0)<=.4 and tests["managed"]
                                  and tests["passage"] and r["cost_pass"])
    if iv is not None:
        tests["smile"] = iv>0
    if stress:
        tests["tail"] = stress["expected_shortfall"] >= -.75*r["risk"] and stress["jump"] >= -300
    return dict(stats=stats, smile=iv, tail=stress, tests=tests)


def dependence(history):
    """Within-arm co-movement on shared entry slots. No cross-portfolio pooling."""
    data = defaultdict(dict)
    for v in history:
        data[v["style"]][v["day"],v["slot"]] = v["pnl"]
    pairs = {}
    for left in sorted(data):
        for right in sorted(data):
            if right <= left:
                continue
            shared = sorted(data[left].keys() & data[right].keys())
            if len(shared)<10 or len({d for d,_ in shared})<3:
                continue
            x,y = [np.array([data[k][i] for i in shared]) for k in (left,right)]
            if min(x.std(),y.std()) > 1e-9:
                pairs[left+"/"+right] = dict(n=len(shared),rho=round(float(np.corrcoef(x,y)[0,1]),4))
    return pairs


def admit(r, held, correlations=None):
    """Stress same-underlying concurrent positions together, with no credit for hedges."""
    active = [v for v in held if v["closed"] is None or v["closed"] >= r["entered"]]
    risk = r["risk"] + sum(v["risk"] for v in active)
    one_way = r["risk"] + sum(v["risk"] for v in active if side(v["style"])==side(r["style"]))
    related = r["risk"] + sum(v["risk"] for v in active if (correlations or {}).get(
        "/".join(sorted((r["style"],v["style"]))),{}).get("rho",0) >= .6)
    take = risk <= 500 and max(one_way,related) <= 300
    if take:
        active.append(r)
    return take, active


def metrics(pairs):
    if not pairs:
        return dict(n=0, delta=None)
    baseline = sum(a for a,b in pairs)
    alternate = sum(b for a,b in pairs)
    return dict(n=len(pairs), original=money(baseline), alternative=money(alternate),
                delta=money(alternate-baseline), changed=sum(a!=b for a,b in pairs),
                saved=money(sum(max(0,b-a) for a,b in pairs)),
                sacrificed=money(sum(max(0,a-b) for a,b in pairs)))


def stop_choice(previous, arm, style):
    """Compare predeclared early exits to holding the original exit, prior dates only."""
    choices = []
    for rule in qqq_seconds.RULES:
        rows = [p["portfolios"][arm]["rules"].get(style, {}).get(rule) for p in previous[-40:]]
        valid = [v for v in rows if v and v["n"]]
        n = sum(v["n"] for v in valid)
        if len(valid) >= 3 and n >= 10:
            score = sum(v["delta"] for v in valid)/(n+20)
            if score > 0:
                choices.append((score, rule))
    return max(choices)[1] if choices else None


def portfolio(engine, arm, rows, train, frames, bars, start, previous, saved, now, plan=None):
    summaries = defaultdict(list)
    forward = defaultdict(list)
    rejected = Counter()
    rules = defaultdict(lambda: defaultdict(list))
    decisions = {}
    correlations = dependence(train)
    if plan is None:
        plan = dict(at=now, choices={k:stop_choice(previous,arm,k) for k in STYLES})
    held = []
    gaps = Counter()
    errors, brier = [], []
    for r in sorted(rows, key=lambda v:(v["entered"],v["style"])):
        if r["underlying"] != "QQQ":
            continue
        slot, style = r["slot"], r["style"]
        key = f"{slot}/{style}"
        if key in decisions:
            raise ValueError("duplicate simulation")
        prediction = saved.get(key)
        take, held = admit(r, held, correlations)
        if prediction is None:
            prediction = predict(r,train,frames.get(slot*300),smile(engine.root,r),scenario(r,bars,start))
            tests = prediction["tests"]
            tests["exposure"] = take
            if all(k in tests for k in FILTERS[:-1]):
                tests["joint"] = all(tests.values())
            prediction.update(at=now, entered=r["entered"], stopping=plan["choices"].get(style))
        if prediction["entered"] != r["entered"] or prediction["at"] > now:
            raise ValueError("receipt identity changed")
        decisions[key] = prediction
        if r["net"] is None:
            gaps["unsettled"] += 1
            continue
        result = outcome(r)
        if not result:
            gaps["unknown_exit"] += 1
            continue
        net = r["net"]
        early = prediction["at"] < r["x"]["trigger"]
        if not early:
            gaps["post_trigger"] += 1
        stats = prediction["stats"]
        if stats["ready"]:
            errors.append(abs(stats["managed"]-net))
            brier.append(sum((p-int(cause==result["cause"]))**2 for cause,p in stats["probabilities"].items()))
        for name, keep in prediction["tests"].items():
            rejected[name] += int(not keep)
            pair = (net, net if keep else 0)
            summaries[name].append(pair)
            if early and key in saved:
                forward[name].append(pair)
        sample = engine.cached.get((arm,style,slot,"QQQ",r["entered"]))
        if not sample or not sample["marks"]:
            gaps["missing_marks"] += 1
            continue
        chosen = prediction["stopping"]
        for rule in qqq_seconds.RULES:
            hit = sample["results"].get(rule)
            if hit is None:
                continue
            price = hit.get(1)
            if not edge.finite(price):
                gaps["unpriced_"+rule] += 1
                continue
            rules[style][rule].append((net,price))
            if rule == chosen:
                summaries["stopping"].append((net,price))
                # A frozen prior-day rule can be tested even on short trades.
                if plan["at"] < r["entered"] and chosen == plan["choices"].get(style):
                    forward["stopping"].append((net,price))
    return dict(stop_plan=plan,decisions=decisions,gaps=dict(gaps),correlations=correlations,
                rules={s:{k:metrics(v) for k,v in group.items()} for s,group in rules.items()},
                matched={k:dict(metrics(summaries[k]), rejected=rejected[k]) for k in MODELS},
                prospective={k:metrics(forward[k]) for k in MODELS},
                diagnostics=dict(n=len(errors),mae=money(mean(errors)) if errors else None,
                                 brier=round(mean(brier),6) if brier else None))


@lru_cache(maxsize=1)
def validation_dates():
    dates = []
    for i in range(260):
        d = FIRST+timedelta(days=i)
        if get_market_session(MarketCalendar.NYSE,d):
            dates.append(str(d))
            if len(dates)==160:
                return dates
    raise ValueError("incomplete trading calendar")


def validate(previous):
    """First 80 eligible sessions within 160 scheduled dates. No rolling retests."""
    days = {p["day"]:p for p in previous}
    result = {}
    calendar = validation_dates()
    end = max(days, default="")
    for arm in ARMS:
        result[arm] = {}
        for model in MODELS:
            samples = []
            gaps = 0
            for day in calendar:
                if day > end or len(samples) == 80:
                    break
                d = days.get(day)
                value = None
                if d and not d["invalid"].get(arm) and not d["portfolios"][arm]["gaps"].get("unsettled"):
                    row = d["portfolios"][arm]["prospective"][model]
                    if row["n"] and edge.finite(row["delta"]) and edge.finite(row["alternative"]):
                        value = row
                else:
                    gaps += 1
                if value is not None:
                    samples.append(value)
            valid = samples
            score = dict(days=len(valid),required=80,missing_sessions=gaps,review=False,
                         net_delta=money(sum(v["delta"] for v in valid)) if valid else None)
            if len(valid)==80 and not gaps:
                stages = [valid[:20],valid[20:30],valid[30:]]
                p = shadow_forward.sign_flip([round(v["delta"]*100) for v in stages[-1]])
                score.update(p_adjusted=min(1,p*len(ARMS)*len(MODELS)),
                             stages=[money(sum(v["delta"] for v in g)) for g in stages])
                score["review"] = (score["p_adjusted"]<.05 and min(score["stages"])>0
                                   and all(sum(v["alternative"] for v in g)>0 for g in stages))
            result[arm][model] = score
    return result


@lru_cache(maxsize=96)
def prior_report(path, stamp):
    if path.stat().st_size > 4000000:
        raise ValueError("oversize evidence")
    value = json.loads(path.read_bytes())
    if value["version"] != 1 or value["mode"] != "shadow" or path.name != f"managed-edge-{value['day']}.json":
        raise ValueError("report mismatch")
    for arm in value["portfolios"].values():
        arm.pop("decisions", None)
    value.pop("validation", None)
    return value


def study(engine, folder, session, now, frames, report):
    from review.shadow_engine import history
    day = session.session_date
    date_key = str(day)
    name = f"managed-edge-{day}.json"
    previous = []
    files = sorted(p for p in folder.glob("managed-edge-????-??-??.json") if p.name < name)
    for p in sorted(set(files[:160]+files[-40:])):
        entry = prior_report(p,p.stat().st_mtime_ns)
        if entry["closed"] and entry["day"]>=str(FIRST) and entry["at"]<session.market_open.timestamp():
            previous.append(entry)
    saved = {}
    if (folder/name).exists():
        stored = json.loads((folder/name).read_bytes())
        if stored["day"]!=date_key or stored["mode"]!="shadow" or stored["version"]!=1:
            raise ValueError("wrong checkpoint")
        saved = stored["portfolios"]
    training_data, gaps = training(engine.root,day)
    bars = history(engine.root,day)
    portfolios = {}
    for arm in ARMS:
        portfolios[arm] = portfolio(engine,arm,engine.trials[arm],training_data[arm],frames,bars,
                                    session.market_open.timestamp(),previous,
                                    saved.get(arm,{}).get("decisions",{}),now,saved.get(arm,{}).get("stop_plan"))
        if not saved.get(arm,{}).get("decisions",{}).keys() <= portfolios[arm]["decisions"].keys():
            raise ValueError("lost evidence")
    invalid = {a:report["portfolios"][a]["invalid"] for a in ARMS}
    result = dict(version=1,day=date_key,at=now,closed=now>=session.market_close.timestamp(),
                  mode="shadow",promotion=False,invalid=invalid,training_gaps=gaps,portfolios=portfolios)
    result["validation"] = validate(previous+([result] if result["closed"] else []))
    return result
