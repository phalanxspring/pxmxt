from datetime import date
import json
from app.services import qqq_profit as q

DAY = date(2026,12,28)
SIGNAL = dict(gain=100,risk=400,cost=10,target=30,spot=101)
TERMS = dict(gain=100,stop=100,cash=100,opening_cost=1.65,
             trigger_net=31,legs=[["A",-1]])


def test_pretrade_limits():
    f=q.filters("bear_call",SIGNAL,100)
    assert f["reward25"] and not f["reward35"]
    assert not f["cost25"] and f["cost50"]
    assert not f["direction"] and not f["combined"]
    assert q.filters("bull_put",SIGNAL,100)["combined"]
    assert q.filters("bull_put",SIGNAL,None)["direction"] is None
    assert q.filters("long_call",dict(SIGNAL,gain=None),100)["combined"] is None


def test_skip_break_even_and_missing():
    r=q.summarize([(10,False),(-9,False),(0,0),(8,None)])
    assert r["n"]==3 and r["missing"]==1 and r["kept"]==1
    assert r["missed"]==10 and r["avoided"]==9 and r["delta"]==-1
    assert q.summarize([(3,None)])["net"] is None


def test_threshold_clock_and_overlap():
    def book(slot):
        return {"A":(slot*300+20,.49,.50,10)}
    assert q.expanded(TERMS,300,32,60,500,book) is None
    assert q.expanded(TERMS,300,32,45,299,book) is None
    assert q.expanded(TERMS,300,32,45,2000,book)==(320,46.7)
    assert q.expanded(TERMS,300,32,60,2000,book)==(1220,46.7)
    assert q.expanded(TERMS,300,32,60,2000,lambda _:{"A":(320,2,2.1,10)})[1] < -100
    rows=[("bear_call",0,100,json.dumps(TERMS),300,32,"profit target",json.dumps(SIGNAL)),
          ("bear_call",1,400,"{}",600,-10,"protective stop",json.dumps(SIGNAL))]
    r=q.study(rows,lambda _:100,book,2000)
    assert r["45"]["kept"]==2 and r["60"]["kept"]==1
    assert r["60"]["avoided"]==10 and r["60"]["delta"]==24.7


def test_no_archive(tmp_path):
    assert q.report(tmp_path,DAY)["groups"]["all"]["closed"]==0
    assert not q.report(tmp_path,date(2026,12,27))["groups"]


def test_quant_same_candidates(tmp_path):
    from app.services import flow_pairs as f
    db=f.store(tmp_path)
    with db:
        db.execute("INSERT INTO pairs VALUES(?,?,?,?,?,?,?)",(
            1,str(DAY),"{}",json.dumps({"bear_call":{"decision":"skip"},"bull_put":{"decision":"include"}}),
            '{"bear_call":"include","bull_put":"include"}',
            '{"bear_call":[-12,true,false,true],"bull_put":[30,true,true,null]}',
            '{"bear_call":"include"}'))
    db.close()
    r=q.report(tmp_path,DAY)
    m=r["groups"]["all"]["models"]
    assert m["quant"]["trades"]==1 and m["quant"]["net"]==-12
    assert m["primary"]["net"]==0 and m["primary"]["skips"]==1
    assert r["coverage"]["missing_challenger"]==1
    assert "quant" not in f.comparison_period(tmp_path,DAY,DAY)["groups"]["all"]
