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


def test_net_policy_and_regimes():
    r = q.profit_review
    assert r.regime(101,100,100)=="rising"
    assert r.regime(99,100,100)=="falling"
    assert r.regime(100,101,100)=="reversal"
    assert r.regime(100,None,100)=="unknown"
    assert r.regime(100,100,100)=="muted"
    candidate = dict(SIGNAL,ev=10)
    assert not r.economics("bull_put",candidate,{},"rising",set())["blocked"]
    assert r.economics("bull_put",candidate,{},"muted",{r.side("bull_call")})["blocked"]==["overlap"]
    poor = r.economics("bear_call",dict(candidate,target=14),dict(trades=20,mean_net=-20),"rising",set())
    assert poor["net_score"]==-5
    assert poor["blocked"]==["regime","payout","expectancy"]


def test_tighter_stop_coverage_and_execution_costs():
    x = dict(TERMS,risk=100)
    books = lambda slot: {"A": (slot*300+1,1.09,1.10,10)}
    assert q.tighter(x,100,500,20,10,books)==-13.30
    assert q.tighter(x,100,500,20,15,books)==20
    assert q.tighter(x,100,250,20,15,books) is None
    assert q.tighter(x,100,500,20,20,lambda slot:{}) is None
    assert set(q.TARGETS)=={40,45,50,60,75}


def test_prospective_review_no_trade_and_matched_only(tmp_path,monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock
    from types import SimpleNamespace
    r=q.profit_review
    session=q.get_market_session(q.MarketCalendar.NYSE,DAY)
    slot=int(session.market_open.timestamp())//300+5
    (tmp_path/"enabled").touch()
    monkeypatch.setattr(r,"time",SimpleNamespace(time=lambda:slot*300+35))
    evidence={"bull_put":dict(net_score=-5,blocked=["expectancy"])}
    monkeypatch.setattr(r,"prepare",lambda *a:evidence)
    ask=AsyncMock(return_value=dict(pick="skip",reason="expectancy"))
    monkeypatch.setattr(r.ai,"ask",ask)
    asyncio.run(r.review(tmp_path,session,slot,{},{}))
    assert ask.await_args.args[-1]["pick"]["enum"]==["skip"]
    assert not (tmp_path/q.paper.FILE).exists()
    db=q.flow_pairs.store(tmp_path)
    with db:
        db.execute("INSERT INTO pairs VALUES(?,?,?,?,?,?,?)",(slot,str(DAY),"{}","{}","{}",None,"{}"))
    assert r.results(tmp_path,DAY)[0]["net"] is None
    with db:
        db.execute("UPDATE pairs SET scored=?",('{"bull_put":[-18,true,true,false]}',))
    db.close()
    row=r.results(tmp_path,DAY)[0]
    assert row["primary"]==-18 and row["net"]==0
    (tmp_path/"pause-ai").touch()
    asyncio.run(r.review(tmp_path,session,slot,{},{}))
    assert ask.await_count==1


def test_overlapping_excluded_fill_frees_next_slot(tmp_path):
    from contextlib import closing
    with closing(q.paper.ledger(tmp_path)) as db, db:
        for style,slot,start,end,net in [
            ("bull_call",1,100,300,10), ("bull_put",2,200,600,-50),
            ("bull_call",3,400,700,30), ("bear_put",4,450,800,20)]:
            key = (str(DAY),"QQQ",style,slot)
            db.execute("INSERT INTO signals VALUES(?,?,?,?,?,?,?)",
                       (*key,start-1,json.dumps(dict(SIGNAL,ev=3)),"entered"))
            db.execute("INSERT INTO trials VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (*key,start,json.dumps(dict(TERMS,risk=400)),end,net,end,"protective stop"))
    r=q.report(tmp_path,DAY)["groups"]
    assert r["all"]["scenarios"]["overlap"]["net"]==60
    assert r["bull_put"]["scenarios"]["overlap"]["kept"]==0
    assert r["all"]["scenarios"]["net_policy"]["missing"]==4
