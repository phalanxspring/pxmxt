"""Retrospective QQQ challengers. No transaction, account or ranking dependencies."""
from collections import defaultdict
from statistics import fmean
from math import sqrt
from functools import lru_cache

from app.analytics.qqq_history import observations, WARMUP

# Secondary-source snapshot and effective changes documented in docs/nas-server/14.
OCTOBER = frozenset("""ADBE AMD ABNB ALNY GOOGL GOOG AMZN AEP AMGN ADI AAPL AMAT APP ARM ASML
ALAB ADSK ADP AXON BKR BKNG AVGO CDNS CTAS CSCO CCEP CMCSA CEG CPRT CRWV COST CRWD CSX DDOG
DXCM FANG DASH EXC FAST FER FTNT GEHC GILD HONA HON IDXX INTC INTU ISRG KDP KLAC LRCX LIN
LITE MAR MRVL MELI META MCHP MU MSFT MSTR MRNA MDLZ MPWR MNST NBIS NFLX NVDA NXPI ORLY ODFL
PCAR PLTR PANW PAYX PYPL PDD PEP QCOM REGN RKLB ROP ROST SNDK STX SHOP SPCX SBUX SNPS TMUS
TTWO TER TSLA TXN TRI VRTX WMT WDC WDAY XEL""".split())
CHANGES = (
    ("2026-10-09", "MRNA", "WBD"),
    ("2026-09-14", "", "KHC"),
    ("2026-08-04", "", "EA"),
    ("2026-07-07", "SPCX", ""),
    ("2026-06-29", "HONA", ""),
    ("2026-06-22", "ALAB CRWV NBIS RKLB TER", "CHTR CTSH INSM VRSK ZS"),
    ("2026-05-18", "LITE", "CSGP"),
    ("2026-04-20", "SNDK", "TEAM"),
)
GROUPS = {
    "Sectors": "XLK XLF XLE XLV XLI XLY XLP XLU XLB XLRE XLC",
    "Technology": "SOXX IGV SKYY",
    "Equal weight": "QEW",
    "Volatility ETF": "VIXY",
    "Rates": "SHY IEI IEF TIP BIL",
    "Credit": "HYG JNK LQD EMB",
    "Commodities": "GLD SLV USO UNG CPER DBC",
    "Currencies": "UUP FXE FXY",
    "International": "FXI EWJ EWY EWT MCHI EWG EEM EFA ACWI EWU",
}
STOCKS = OCTOBER.union(*(removed.split() for _, _, removed in CHANGES))
ETFS = tuple(s for group in GROUPS.values() for s in group.split())
UNIVERSE = ETFS + tuple(sorted(STOCKS))


@lru_cache(maxsize=256)
def members(day):
    if not "2026-03-01" <= day <= "2026-12-18":
        return frozenset()
    names = set(OCTOBER)
    for effective, added, removed in CHANGES:
        if day < effective:
            names.difference_update(added.split())
            names.update(removed.split())
    return frozenset(names)


def bucket(value, threshold):
    return "up" if value > threshold else "down" if value < -threshold else "flat"


def snapshot(day, series, i, public):
    """series is pre-aligned OHLCV arrays. Only read through completed bar i."""
    move = {s: b[i][4] / b[i-3][4] - 1 for s,b in series.items()}
    q = move["QQQ"]
    values = {}
    signals = {}
    names = members(day)
    stocks = sorted(names.intersection(move))
    values.update(matched=len(stocks), expected=len(names))
    if names and len(stocks) >= .90 * len(names):
        breadth = fmean(move[s] > 0 for s in stocks)
        volumes = {s: sum(row[5] for row in series[s][i-2:i+1]) for s in stocks}
        share = sum(v for s,v in volumes.items() if move[s] > 0) / sum(volumes.values())
        values.update(breadth=breadth, advancing_volume=share,
                      leaders=sorted(stocks,key=lambda s:-abs(move[s]))[:3])
        signals["Breadth"] = bucket(breadth-.5,.1)
        signals["Volume participation"] = bucket(share-.5,.1)
        signals["Concentration"] = bucket(q-fmean(move[s] for s in stocks),.001)
    for group, symbols in GROUPS.items():
        basket = symbols.split()
        if all(s in move for s in basket):
            avg = fmean(move[s] for s in basket)
            values[group] = avg
            signals[group] = bucket(avg,.0005)
    for label, a, b in (("Rotation","XLK","XLP"),("Credit stress","HYG","IEF"),
                        ("Semis vs QQQ","SOXX","QQQ"),("Dollar vs QQQ","UUP","QQQ")):
        if a in move and b in move:
            signals[label] = bucket(move[a]-move[b],.001)
    for name in ("Premarket breadth","Opening breadth","Prior extended breadth"):
        if name in public:
            signals[name] = bucket(public[name]-.5,.1)
    for symbol in ("SKEW","VVIX"):
        if symbol in public:
            threshold = 140 if symbol=="SKEW" else 110
            signals[symbol] = "high" if public[symbol]>=threshold else "normal"
    if "VXN" in public:
        signals["VXN"] = "high" if public["VXN"] >= 25 else "normal"
    for label, a, b, threshold in (("Yield curve","10Y","2Y",0),
                                    ("Volatility premium","VXN","VIX",4),
                                    ("Term structure","VIX9D","VIX3M",0)):
        if a in public and b in public:
            signals[label] = bucket(public[a]-public[b],threshold)
    if "Breadth" in signals and "Rotation" in signals:
        signals["Regime"] = signals["Breadth"] + "/" + signals["Rotation"]
    return signals, values


def compare(sessions):
    """Expanding matched trials. Each slot contributes once per date, side and model."""
    prior = defaultdict(lambda: [0,0,0])
    cohorts = defaultdict(list)
    scores = defaultdict(lambda: [0,0.,0.,0.,0.,set()])
    windows = defaultdict(lambda: [0,0,0])
    chosen = []
    previous = ""
    latest = None
    for index,(day, bars, close, series, public) in enumerate(sessions):
        if day <= previous:
            raise ValueError("Unordered sessions")
        previous = day
        slots = {}
        cases = []
        pending = []
        for row in observations(bars,close):
            if row["distance"] != .005 or not row["window"].endswith(":00"):
                continue
            slot, side = row["window"],row["side"]
            if slot not in slots:
                i = (int(slot[:2])-9)*12-7
                slots[slot] = snapshot(day,series,i,public)
            signals,values = slots[slot]
            key = (slot,side,row["trend"],row["vol"])
            n,safe,touch = prior[key]
            base = (safe+10*row["baseline"])/(n+10)
            path = (touch+1)/(n+2)
            result = int(row["safe"]),int(row["touched"])
            pending.append((key,result))
            for name,state in signals.items():
                k = (*key,name,state)
                m,w,h = prior[k]
                p = (w+20*base)/(m+20)
                t = (h+20*path)/(m+20)
                if index >= WARMUP and m:
                    score = scores[name]
                    score[0] += 1
                    for j,v in enumerate((base,p,path,t)):
                        score[j+1] += (v-result[j//2])**2
                    score[5].add(day)
                pending.append((k,result))
                if name == "Regime":
                    cases.append(dict(time=slot,side=side,strike=row["strike"],matches=m,
                        analogs=cohorts[k][-3:],baseline=base,close=p,touch=t,
                        regime=state,observed_safe=row["safe"],observed_touch=row["touched"]))
        # Select before the open using only earlier completed sessions.
        picks = []
        for side in ("call","put"):
            eligible = [( (good-hit)/(n+20),slot,n) for (direction,slot),(n,good,hit)
                        in windows.items() if direction==side and n>=WARMUP]
            if eligible:
                _,slot,n = max(eligible)
                picks.append(dict(side=side,time=slot,prior=n))
        for case in cases:
            k = (case["side"],case["time"])
            if any((p["side"],p["time"])==k for p in picks):
                chosen.append(case)
            if case["matches"]>=5:
                windows[k][0] += 1
                windows[k][1] += case["observed_safe"]
                windows[k][2] += case["observed_touch"]
        for k,(safe,touch) in pending:
            stats = prior[k]
            stats[0] += 1
            stats[1] += safe
            stats[2] += touch
            if len(k)>4 and k[-2]=="Regime":
                cohorts[k].append(day)
        if slots:
            at = max(slots)
            latest = dict(day=day,time=at,signals=slots[at][0],values=slots[at][1],
                          public=public,cases=cases,picks=picks)
    tests = [dict(name=name,n=n,days=len(dates),base=a/n,model=b/n,
                  touch_base=c/n,touch_model=d/n)
             for name,(n,a,b,c,d,dates) in sorted(scores.items())]
    return dict(latest=latest,tests=tests,shadow=True,selected=len(chosen),
                safe=sum(c["observed_safe"] for c in chosen),
                touched=sum(c["observed_touch"] for c in chosen))


def correlation(pairs):
    if len(pairs)<20:
        return None
    x,y = zip(*pairs)
    a,b = fmean(x),fmean(y)
    scale = sqrt(sum((v-a)**2 for v in x)*sum((v-b)**2 for v in y))
    return sum((u-a)*(v-b) for u,v in pairs)/scale if scale else None


def daily_study(rows):
    """Aligned daily returns, retrospective only. No bridging a missing peer close."""
    values = defaultdict(dict)
    for symbol,day,price in rows:
        values[symbol][day] = price
    q = values["QQQ"]
    dates = sorted(q)
    results = []
    for symbol,peer in sorted(values.items()):
        if symbol=="QQQ":
            continue
        same,lead = [],[]
        for i in range(1,len(dates)):
            a,b = dates[i-1:i+1]
            if a not in peer or b not in peer:
                continue
            x = peer[b]/peer[a]-1
            same.append((x,q[b]/q[a]-1))
            if i+1<len(dates):
                lead.append((x,q[dates[i+1]]/q[b]-1))
        results.append(dict(symbol=symbol,n=len(same),matched=correlation(same),
                            last20=correlation(same[-20:]),lead=correlation(lead)))
    return results
