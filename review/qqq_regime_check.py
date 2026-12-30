"""Rolling, same-clock QQQ validation. A slot can see only completed bars."""
from collections import defaultdict
from contextlib import closing
from datetime import date
import json
import math
from statistics import mean, median

from app.services.qqq_history import FILE
from review import qqq_edge as edge
from review.qqq_audit import grid

START = date(2026, 12, 30)
WINDOW = 60


def histories(root, end):
    if not (root/FILE).is_file():
        return {}, 0
    with closing(edge.read(root/FILE)) as db:
        records = db.execute("""SELECT day,bars FROM sessions WHERE symbol='QQQ'
            AND day<=? ORDER BY day DESC LIMIT 300""",(str(end),)).fetchall()
    valid = {}
    for d, raw in reversed(records):
        try:
            valid[d] = grid(d,json.loads(raw))
        except (ValueError, TypeError, OverflowError):
            continue
    return valid, len(records)-len(valid)


def slots(bars):
    # Six-bar log return relative to six-bar realized volatility.
    out = {}
    for i in range(6,len(bars)):
        prices = [bars[i-6,1], *bars[i-6:i,4]]
        changes = [math.log(b/a) for a,b in zip(prices,prices[1:])]
        move = sum(changes)
        rv = math.sqrt(sum(x*x for x in changes))
        direction = 1 if move>0 else -1 if move<0 else 0
        state = ("range" if abs(move)<=rv else "rising" if direction>0 else "falling")
        reversal = realized = None
        if i+6<=len(bars):
            path = [prices[-1], *bars[i:i+6,4]]
            future = [math.log(b/a) for a,b in zip(path,path[1:])]
            realized = 10000*math.sqrt(sum(x*x for x in future))
            if direction:
                reversal = int(direction*sum(future)<0)
        out[i] = (state,rv,reversal,realized)
    return out


def classify(point, reference):
    state,rv = point[:2]
    return state+(" / elevated" if rv>median(reference) else " / quiet")


def evaluate(prior, today):
    regimes, scores = {}, []
    for i,point in today.items():
        group = [d[i] for d in prior if i in d and d[i][3] is not None]
        if len(group)<40:
            continue
        ref = [v[1] for v in group]
        label = classify(point,ref)
        regimes[i] = label
        if point[3] is None:
            continue
        cutoff = median(ref)
        peers = [v for v in group if v[0]==point[0] and (v[1]>cutoff)==(point[1]>cutoff)]
        if len(peers)<5:
            continue
        def losses(rows):
            error = abs(point[3]-median(r[3] for r in rows))
            outcomes = [r[2] for r in rows if r[2] is not None]
            brier = None
            if point[2] is not None and len(outcomes)>=5:
                p = (sum(outcomes)+1)/(len(outcomes)+2)
                brier = (p-point[2])**2
            return error,brier
        base, model = losses(group), losses(peers)
        scores.append((label,base,model))
    return regimes,scores


def summarize(daily):
    result = {}
    for index,metric in enumerate(("volatility_mae_bp","reversal_brier")):
        by_day = []
        for observations in daily:
            rows = [(a[index],b[index]) for _,a,b in observations
                    if a[index] is not None and b[index] is not None]
            if rows:
                by_day.append((len(rows),mean(a for a,b in rows),mean(b for a,b in rows)))
        if not by_day:
            result[metric] = None
            continue
        delta = [a-b for _,a,b in by_day]
        result[metric] = dict(sessions=len(delta),slots=sum(n for n,_,_ in by_day),
            baseline=mean(a for _,a,b in by_day), model=mean(b for _,a,b in by_day),
            improvement=mean(delta), interval=edge.interval(delta))
    return result


def study(root, day, historical=False):
    if historical and day>=START:
        raise ValueError("separate forward evidence")
    valid, invalid = histories(root,day)
    prior, daily, by_state = [], [], defaultdict(list)
    labels = {}
    for d,bars in valid.items():
        today = slots(bars)
        if (historical or d==str(day)) and len(prior)>=WINDOW:
            states, rows = evaluate(prior[-WINDOW:], today)
            daily.append(rows)
            groups = defaultdict(list)
            for row in rows:
                groups[row[0]].append(row)
            for state,group in groups.items():
                by_state[state].append(group)
            if d==str(day):
                labels = {int(bars[i,0]//300):v for i,v in states.items()}
        prior.append(today)
    return labels, dict(valid=len(valid), invalid=invalid, current=str(day) in valid,
                        overall=summarize(daily), by_state={k:summarize(v) for k,v in by_state.items()})
