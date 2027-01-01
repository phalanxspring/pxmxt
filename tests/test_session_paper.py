import asyncio
from contextlib import closing
from datetime import date
from unittest.mock import AsyncMock

import pytest

from app.services import session_paper as p
from app.analytics.session_paper import Contract,screen
from app.market_calendar import MarketCalendar,get_market_session

DAY=date(2026,12,16)
SESSION=get_market_session(MarketCalendar.NYSE,DAY)
T=SESSION.market_open.timestamp()+60
END=SESSION.market_close.timestamp()
A="QQQ   261216C00601000"
B="QQQ   261216C00602000"


def books(now=T):
    return [Contract(A,601,"call",1.3,1.32,.10,now,10),
            Contract(B,602,"call",1,1.02,.10,now,10)]


def candidate():
    return screen("QQQ",SESSION,T,600,T,books())["bear_call"]


def test_screen():
    x=candidate()
    assert x["cash"]==28 and x["cost"]==6.6 and x["risk"]==78.6
    assert x["gain"]==21.4 and x["pop"]>=.6
    assert not screen("QQQ",SESSION,T,600,T-20,books())
    assert not screen("NDX",SESSION,T,600,T,books())
    assert not screen("QQQ",SESSION,END-900,600,END-900,books(END-900))
    assert not screen("QQQ",SESSION,T,600,T,books(T-16))


def pending_case(root):
    (root/"enabled").touch()
    with closing(p.ledger(root)) as db:
        for i in range(2):
            with db:
                db.execute("insert into scans values(?,?,?,'started',NULL)",(str(DAY),"QQQ",i))
            p.finish(db,str(DAY),"QQQ",i,{"bear_call":candidate()},{"bear_call":"include"},T,END)
        assert db.execute("select count(*) from trials").fetchone()[0]==0
        assert db.execute("select count(*) from signals").fetchone()[0]==1


def open_case(root):
    pending_case(root)
    p.event(root,quotes(T+1,1.30),T+1,"stream")
    assert len(p.report(root)["trades"])==1


def quotes(t,ask):
    return {s:dict(symbol=s,realtime=True,quote=dict(quoteTime=int(t*1000),bidPrice=b,
            askPrice=a,bidSize=1,askSize=1)) for s,b,a in [(A,ask-.01,ask),(B,1,1.01)]}


@pytest.mark.parametrize("ask,reason,net",[(1.1,"profit target",11.4),(1.5,"protective stop",-28.6)])
def test_persistent_exits(tmp_path,ask,reason,net):
    open_case(tmp_path)
    calls=[]
    def fetch(names):
        calls.append(names)
        return quotes(T+19,ask)
    p.watch(tmp_path,T+20,fetch,lambda:T+20)
    p.watch(tmp_path,T+21,fetch,lambda:T+21)
    assert calls==[[A,B]]
    assert p.report(tmp_path)["trades"][0]["reason"]==reason+" pending"
    p.event(tmp_path,quotes(T+22,ask),T+22,"stream")
    report=p.report(tmp_path)
    assert report["net"]==net and report["trades"][0]["reason"]==reason
    assert len(report["rows"])==16
    with closing(p.ledger(tmp_path)) as db:
        assert p.prior(db,str(DAY),"QQQ")==[]
        assert p.prior(db,"2026-12-17","QQQ")[0][1]==1


def test_delayed_no_fill_and_close(tmp_path):
    open_case(tmp_path)
    stale=quotes(T+10,1.1)
    stale[A]["realtime"]=False
    p.watch(tmp_path,T+10,lambda names:stale,lambda:T+10)
    p.watch(tmp_path,T+11,lambda names:pytest.fail("duplicate"),lambda:T+11)
    assert p.report(tmp_path)["trades"][0]["reason"]=="open"
    p.watch(tmp_path,END-899,lambda names:quotes(END-900,1.2),lambda:END-899)
    p.event(tmp_path,quotes(END-898,1.2),END-898,"stream")
    assert p.report(tmp_path)["trades"][0]["reason"]=="session close"


def test_missing_close(tmp_path):
    open_case(tmp_path)
    p.watch(tmp_path,END)
    report=p.report(tmp_path)
    assert report["net"]==0 and report["trades"][0]["reason"]=="unresolved"
    assert all(x["rate"] is None for x in report["rows"])


def test_unavailable_model_blocks_entry(tmp_path):
    with closing(p.ledger(tmp_path)) as db:
        for answers,now in (({},T),({"bear_call":"skip"},T),({"bear_call":"include"},T+16)):
            p.finish(db,str(DAY),"QQQ",1,{"bear_call":candidate()},answers,now,END)
        assert not db.execute("select * from trials").fetchall()


def test_index_reject_delayed_and_am():
    raw=dict(symbol="$NDX",underlying=dict(symbol="$NDX",quoteTime=T*1000),
             underlyingPrice=600,status="SUCCESS",isDelayed=False,putExpDateMap={})
    row=dict(symbol="NDXP  261216C00601000",optionRoot="NDXP",nonStandard=False,mini=False,
             multiplier=100,putCall="CALL",settlementType="P",daysToExpiration=0,strikePrice=601,
             volatility=12,quoteTimeInLong=T*1000,bid=1,ask=1.02,bidSize=1,askSize=1)
    raw["callExpDateMap"]={str(DAY)+":0":{"601.0":[row]}}
    assert p.ndx_books(raw,DAY)[2][0].eligible("NDX",DAY,T)
    with pytest.raises(ValueError):
        p.ndx_books(dict(raw,isDelayed=True),DAY)
    row["optionRoot"]="NDX"
    with pytest.raises(ValueError):
        p.ndx_books(raw,DAY)


def test_wrong_root_is_excluded(tmp_path,monkeypatch):
    monkeypatch.setattr(p,"snapshot",lambda *_:(600,T,books()))
    monkeypatch.setattr(p,"time",type("Clock",(),{"time":lambda:T}))
    ask=AsyncMock(return_value={"bear_call":"include"})
    monkeypatch.setattr(p.ai,"ask",ask)
    for _ in range(2):
        asyncio.run(p.scan(tmp_path,"NDX",SESSION,1))
    assert not ask.await_count  # QQQ contracts cannot qualify as NDXP.


def test_qwen_approval_persists_once(tmp_path,monkeypatch):
    monkeypatch.setattr(p,"time",type("Clock",(),{"time":lambda:T+80}))
    monkeypatch.setattr(p,"snapshot",lambda *_:(600,T+80,books(T+80)))
    ask=AsyncMock(return_value={"bear_call":"include"})
    monkeypatch.setattr(p.ai,"ask",ask)
    for _ in range(2):
        asyncio.run(p.scan(tmp_path,"QQQ",SESSION,1))
    assert ask.await_count==1 and A not in str(ask.await_args)
    assert sum(row["pending"] for row in p.report(tmp_path)["rows"])==1


def test_late_adverse_exit_and_replay(tmp_path):
    open_case(tmp_path)
    for t,ask in [(2,1.10),(2.1,1.10),(3,1.50),(4,1.10)]:
        p.event(tmp_path,quotes(T+t,ask),T+t,"stream")
    result=p.report(tmp_path)
    assert result["net"]==-28.6
    trade=result["trades"][0]
    assert trade["reason"]=="profit target"
    assert trade["execution"]["exit_drift"]==40
    assert trade["execution"]["exit_delay"]==1


def test_missing_and_skewed(tmp_path):
    pending_case(tmp_path)
    for t in (.1,1,2,3,4):
        data=quotes(T+t,1.30)
        if t==1:
            del data[B]
        if t==2:
            data[B]["quote"]["quoteTime"]-=500
        if t==3:
            data[A]["quote"]["askSize"]=0
        if t==4:
            data[B]["realtime"]=False
        p.event(tmp_path,data,T+t,"stream")
        assert not p.report(tmp_path)["trades"]
    p.event(tmp_path,quotes(T+16,1.30),T+16,"stream")
    assert sum(x["missed"] for x in p.report(tmp_path)["rows"])==1


def test_entry_recheck(tmp_path):
    pending_case(tmp_path)
    p.watch(tmp_path,T+1,lambda names:quotes(T+1,1.1),lambda:T+1)
    assert not p.report(tmp_path)["trades"]
    assert sum(x["missed"] for x in p.report(tmp_path)["rows"])==1
    assert p.impact(1,1.2,1)==4
    assert p.impact(1,1.2,5)==2


def test_stream_adapter(tmp_path,monkeypatch):
    from app.services import paper_stream as feed
    pending_case(tmp_path)
    monkeypatch.setattr(feed,"time",type("Clock",(),{"time":lambda:T+1}))
    worker=feed.Feed(tmp_path)
    stream=AsyncMock()
    assert asyncio.run(worker.sync(stream,T))=="subscribed"
    stream.level_one_option_subs.assert_awaited_once_with([A,B])
    rows=[dict(key=name,BID_PRICE=bid,ASK_PRICE=ask,BID_SIZE=1,ASK_SIZE=1,
               QUOTE_TIME_MILLIS=int((T+1)*1000)) for name,bid,ask in [(A,1.29,1.30),(B,1,1.01)]]
    for flag in (None,True,False):
        worker.receive({"content":[dict(q,delayed=flag) for q in rows]})
    assert worker.queue.qsize()==1
    p.event(tmp_path,worker.queue.get_nowait()[1],T+1,"stream")
    assert p.report(tmp_path)["trades"][0]["execution"]["entry_source"]=="stream"
    worker.receive({"content":[dict(q,delayed=False) for q in rows]})
    assert worker.queue.empty()


def seed_history(root):
    with closing(p.ledger(root)) as db,db:
        for i,d in enumerate((11,11,14,14,15,16,17)):
            day=f"2026-12-{d}"
            terms=dict(legs=[[A,-1],[B,1]],entry_source="poll",exit_source="stream",
                       entry_delay=3 if i==0 else .5,exit_delay=1,entry_drift=2,exit_drift=-1,cost=6.60)
            db.execute("insert into scans values(?,?,?,'reviewed',NULL)",(day,"QQQ",i))
            db.execute("insert into trials values(?,?,?,?,?,?,?,?,?,?)",
                       (day,"QQQ","bear_call",i,1,p.encode(terms),2,-2 if i==0 else 3,2,"profit target"))


def test_history_cutoff_and_costs(tmp_path):
    seed_history(tmp_path)
    with closing(p.ledger(tmp_path)) as db:
        profiles=p.fill_history.profiles
        assert not profiles(db,"NDX",str(DAY))
        assert not profiles(db,"QQQ","2026-12-15")
        x=profiles(db,"QQQ",str(DAY))["bear_call"]
        assert (x["trades"],x["sessions"],x["mean_net"],x["mean_gross"])==(5,3,2,8.6)
        assert x["mean_slippage"]==4 and x["wins_erased"]==1
        assert x["slow"]==dict(count=1,mean_net=-2)
        assert x["median_entry_ms"]==500 and x["median_exit_ms"]==1000
        db.execute("update trials set closed=NULL,reason='unresolved' where slot=0")
        assert not profiles(db,"QQQ",str(DAY))


def test_history_discovery_prompt(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from app.services import live_analysis as live
    seed_history(tmp_path)
    rows=[SimpleNamespace(rank=i,strategy="bear_call",contracts=(A,B),net_pop=.7,
                          expected_net_pnl=3,maximum_loss=40) for i in (1,2)]
    data=p.fill_history.discovery(tmp_path/p.FILE,"QQQ",SESSION.market_open,
                                  [{"expiry":str(DAY)},{"expiry":"2026-12-17"}],rows)
    assert data["bear_call"]["ranks"]==[1]
    mock=AsyncMock(return_value=p.encode(dict(preferred_rank=1,compare_rank=2,
                    focus="expected_net_pnl",emphasis="none",notes=["NN","NN"])))
    monkeypatch.setattr(live,"_completion",mock)
    asyncio.run(live._choose(rows,{},"local",False,dict(execution_history=data)))
    messages=mock.await_args.args[1]["messages"]
    assert "Never subtract again" in messages[0]["content"]
    assert "mean_slippage" in messages[1]["content"] and A not in str(messages)


def test_history_auto_prompt(tmp_path,monkeypatch):
    seed_history(tmp_path)
    monkeypatch.setattr(p,"time",type("Clock",(),{"time":lambda:T+80}))
    monkeypatch.setattr(p,"snapshot",lambda *_:(600,T+80,books(T+80)))
    ask=AsyncMock(return_value={"bear_call":"skip"})
    monkeypatch.setattr(p.ai,"ask",ask)
    asyncio.run(p.scan(tmp_path,"QQQ",SESSION,99))
    assert ask.await_args.args[2]["execution_history"]["bear_call"]["wins_erased"]==1
    assert "Never subtract again" in ask.await_args.args[1]
    with closing(p.ledger(tmp_path)) as db:
        assert not db.execute("select 1 from signals where slot=99").fetchall()
        assert "skip" in db.execute("select details from scans where slot=99").fetchone()[0]


def test_qqq_shadow_cannot_override_primary(tmp_path,monkeypatch):
    from app.services import flow_context,flow_pairs
    context=dict(at=T+80,days=15,classified=8,qwen_reviewed=15,coverage_flags=9,
                 futures_vs_book="oppose",next_5m_up=13)
    monkeypatch.setattr(flow_context,"evidence",lambda *_:context)
    clock=type("Clock",(),{"time":lambda:T+80})
    monkeypatch.setattr(p,"time",clock)
    monkeypatch.setattr(flow_pairs,"time",clock)
    monkeypatch.setattr(p,"snapshot",lambda *_:(600,T+80,books(T+80)))
    ask=AsyncMock(side_effect=[{"bear_call":state} for state in ("skip","include","include")])
    monkeypatch.setattr(p.ai,"ask",ask)
    asyncio.run(p.scan(tmp_path,"QQQ",SESSION,int(T)//300))
    primary,control,shadow=[a.args[2] for a in ask.await_args_list]
    assert "next_5m_up" not in primary["qqq_analogues"]
    assert "qqq_analogues" not in control
    assert shadow["qqq_analogues"]["next_5m_up"]==13
    assert primary["metrics"]==control["metrics"]==shadow["metrics"]
    with closing(p.ledger(tmp_path)) as db:
        assert not db.execute("select 1 from signals").fetchone()
    assert flow_pairs.report(tmp_path)["pending"]==1


def study_start(root,choices=("include","skip","include"),delay=0):
    from app.services import managed_study as m
    (root/"enabled").touch()
    with closing(p.ledger(root)):
        pass
    m.start(root,SESSION,int(T)//300,{"bear_call":candidate()},
            tuple({"bear_call":choice} for choice in choices),"flat",T+delay,{})


def test_managed_arms_identical_prices_and_separate_records(tmp_path):
    from app.services import managed_study as m,paper_stream
    from datetime import datetime,timezone
    study_start(tmp_path)
    study_start(tmp_path)
    assert paper_stream.desired(tmp_path,T)==(A,B)
    p.watch(tmp_path,T+1,lambda names:quotes(T+1,1.30),lambda:T+1)
    p.event(tmp_path,quotes(T+2,1.1),T+2,"stream")
    p.event(tmp_path,quotes(T+3,1.5),T+3,"stream")
    report=m.report(tmp_path,DAY,DAY)["groups"]["all"]
    assert report["matched"]==1 and report["learning"]["days"]==1
    a,b,c=report["arms"]
    assert a["net"]==c["net"]==-28.6 and a["exits"]=={"profit target":1}
    assert b["avoided"]==28.6 and b["rate"] is None
    assert not p.report(tmp_path)["trades"]
    assert not paper_stream.desired(tmp_path,T+4)
    assert m.step(tmp_path,datetime.fromtimestamp(END+60,timezone.utc))==30
    assert m.step(tmp_path,datetime.fromtimestamp(END+61,timezone.utc))==600
    assert m.report(tmp_path,DAY,DAY)["latest"]["day"]==str(DAY)


def test_managed_expiry_and_missing_exit(tmp_path):
    from app.services import managed_study as m
    study_start(tmp_path)
    p.event(tmp_path,quotes(T+1,1.30),T+1,"stream")
    p.watch(tmp_path,END)
    r=m.report(tmp_path,DAY,DAY)["groups"]["all"]
    assert r["matched"]==0 and r["arms"][0]["states"]=={"unresolved":1}
    assert r["arms"][1]["missed"]==0
    late=tmp_path/"late"
    late.mkdir()
    study_start(late,delay=16)
    assert m.report(late,DAY,DAY)["groups"]["all"]["arms"][0]["states"]=={"expired":1}


def test_prior_memory_and_cutoff(tmp_path):
    from app.services import managed_study as m
    from app.services import qqq_history
    import sqlite3
    study_start(tmp_path)
    with closing(sqlite3.connect(tmp_path/qqq_history.FILE)) as db,db:
        db.execute("create table sessions(symbol,day,close)")
        db.execute("insert into sessions values('QQQ','2026-12-15',600)")
    with closing(p.ledger(tmp_path,p.STUDY)) as db,db:
        for i,d in enumerate((10,10,11,11,14,17)):
            day=f"2026-12-{d}"
            db.execute("insert into cases select ?,?,style,regime,signature,memory,states from cases where slot=?",
                       (i,day,int(T)//300))
            db.execute("insert into trials values(?,?,?,?,?,?,?,?,?,?)",
                       (day,"primary","bear_call",i,1,"{}",2,10 if d<16 else 500,2,"profit target"))
    regime,memory=m.retrieve(tmp_path,SESSION,int(T)//300,{"bear_call":candidate()})
    assert regime=="flat" and memory["bear_call"]["portfolios"]["primary"]["mean_net"]==10
    assert not m.retrieve(tmp_path,SESSION,int(T)//300+40,{"bear_call":candidate()})[1]


def test_managed_budget_is_bounded(tmp_path):
    from app.services import managed_study as m
    with closing(p.ledger(tmp_path,p.STUDY)) as db,db:
        for i in range(5):
            terms=p.encode({"legs":[[f"book{i}",1],[f"leg{i}",-1]]})
            db.execute("insert into trials values(?,?,?,?,?,?,NULL,NULL,NULL,NULL)",
                       (str(DAY),"control",str(i),0,T,terms))
    study_start(tmp_path)
    assert m.report(tmp_path,DAY,DAY)["groups"]["all"]["arms"][0]["states"]=={"capacity":1}
    with closing(p.ledger(tmp_path)) as db,db:
        for i in range(11):
            terms=p.encode({"legs":[[f"regular{i}",1],[f"active{i}",-1]]})
            db.execute("insert into trials values(?,?,?,?,?,?,NULL,NULL,NULL,NULL)",
                       (str(DAY),"QQQ",str(i),0,T,terms))
        assert len(p.names_for(db,str(DAY),tmp_path))==32
        assert len(p.names_for(db,str(DAY)))==22


def test_managed_busy_and_remaining_arm(tmp_path):
    from app.services import managed_study as m
    study_start(tmp_path)
    p.event(tmp_path,quotes(T+1,1.30),T+1,"stream")
    x=dict(candidate(),oldest=T+300)
    m.start(tmp_path,SESSION,int(T)//300+1,{"bear_call":x},
            ({"bear_call":"include"},)*3,"flat",T+300,{})
    arms=m.report(tmp_path,DAY,DAY)["groups"]["all"]["arms"]
    assert arms[0]["states"]=={"open":1,"busy":1}
    assert arms[1]["states"]=={"skip":1,"pending":1}


def test_three_arm_memory_in_both_qwen_paths(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from app.services import managed_study as m,live_analysis as live
    import sqlite3
    study_start(tmp_path)
    with closing(sqlite3.connect(tmp_path/m.HISTORY)) as db,db:
        db.execute("create table sessions(symbol,day,close)")
        db.execute("insert into sessions values('QQQ','2026-12-15',600)")
    with closing(p.ledger(tmp_path,p.STUDY)) as db,db:
        for i,d in enumerate((10,10,11,11,14,15,16,17)):
            day=f"2026-12-{d}"
            db.execute("insert into cases select ?,?,style,regime,signature,memory,states from cases where slot=?",
                       (i,day,int(T)//300))
            for arm,value in zip(m.ARMS,(10,-2,0)):
                db.execute("insert into trials values(?,?,?,?,?,?,?,?,?,?)",
                    (day,arm,"bear_call",i,1,"{}",2,value if i<5 else 500,2 if i!=5 else None,
                     "session close" if i!=5 else "unresolved"))
    x=candidate()
    rows=[SimpleNamespace(rank=i,strategy="bear_call",contracts=(A,B),net_pop=x["pop"],
            expected_net_pnl=x["ev"],maximum_loss=x["risk"] if i!=3 else 300) for i in (1,2,3,4)]
    details=[dict(expiry=str(DAY) if i<4 else "2026-12-17") for i in (1,2,3,4)]
    memory=m.discovery(tmp_path,SESSION.market_open,600,details,rows)
    assert len(memory)==1 and memory[0]["ranks"]==[1,2]
    assert memory[0]["distinct_slots"]==5
    profiles=memory[0]["portfolios"]
    assert [profiles[a]["mean_net"] for a in m.ARMS]==[10,-2,0]
    assert profiles["control"]["losses"]==5 and profiles["challenger"]["wins"]==0
    mock=AsyncMock(return_value=p.encode(dict(preferred_rank=2,compare_rank=1,
                   focus="expected_net_pnl",emphasis="none",notes=["NN"]*4)))
    monkeypatch.setattr(live,"_completion",mock)
    asyncio.run(live._choose(rows,{},"local",False,dict(matched_prior=memory)))
    messages=mock.await_args.args[1]["messages"]
    assert m.GUIDE in messages[0]["content"] and A not in str(messages)
    assert p.json.loads(messages[1]["content"])["matched_prior"]==memory
    monkeypatch.setattr(p,"time",type("Clock",(),{"time":lambda:T+80}))
    monkeypatch.setattr(p,"snapshot",lambda *_:(600,T+80,books(T+80)))
    ask=AsyncMock(return_value={"bear_call":"skip"})
    monkeypatch.setattr(p.ai,"ask",ask)
    asyncio.run(p.scan(tmp_path,"QQQ",SESSION,int(T)//300))
    assert ask.await_args.args[2]["matched_prior"]["bear_call"]["portfolios"]==profiles
    assert m.GUIDE in ask.await_args.args[1]
    with closing(p.ledger(tmp_path,p.STUDY)) as db,db:
        db.execute("delete from trials where symbol='primary' or (symbol='control' and slot=0)")
    sparse=m.discovery(tmp_path,SESSION.market_open,600,details,rows)
    assert list(sparse[0]["portfolios"])==["challenger"]
    assert not m.discovery(tmp_path,SESSION.market_close,600,details,rows)


def test_memory_readiness_and_receipts(tmp_path):
    from app.services import managed_status as status
    from datetime import datetime,timezone
    before=status.status(tmp_path,SESSION.market_open)
    assert len(before["portfolios"])==3
    assert all(r["closest"]["need"]==5 and r["closest"]["days_needed"]==3 for r in before["portfolios"])
    study_start(tmp_path)
    with closing(p.ledger(tmp_path,p.STUDY)) as db,db:
        for i,d in enumerate((10,10,11,11,16)):
            day=f"2026-12-{d}"
            db.execute("insert into cases select ?,?,style,regime,signature,memory,states from cases where slot=?",
                       (i,day,int(T)//300))
            for arm in ("primary","control"):
                db.execute("insert into trials values(?,?,?,?,?,?,?,?,?,?)",
                           (day,arm,"bear_call",i,1,"{}",2,5,2,"session close" if arm=="primary" else "unresolved"))
    result=status.status(tmp_path,SESSION.market_open)
    assert result["portfolios"][0]["closest"]["need"]==1
    assert result["portfolios"][0]["closest"]["days_needed"]==1
    assert result["portfolios"][1]["closest"]["need"]==5
    data=[dict(portfolios={"primary":{}})]
    status.record(tmp_path,"paper",data,100)
    status.record(tmp_path,"paper",data,90)
    status.record(tmp_path,"discovery",data,200)
    after=status.status(tmp_path,datetime.fromtimestamp(END+1,timezone.utc))
    assert after["session"]=="2026-12-17"
    assert after["portfolios"][0]["closest"]["need"]==0
    assert after["portfolios"][0]["receipts"]==dict(paper=100,discovery=200)
    assert not after["portfolios"][1]["receipts"]


def test_readiness_rolling_and_session_floor():
    from app.services.managed_status import progress
    assert progress(["a"]*7)["need"]==2
    assert progress(["a"]*39+["b"])["need"]==2
    assert progress(["a","b","c"])["days_needed"]==0
    assert progress(["a","b","c"])["need"]==2


def test_portfolio_limit_at_recheck(tmp_path):
    from app.services import paper_limits as limits
    pending_case(tmp_path)
    settings=limits.load(tmp_path)
    settings.open_risk=limits.Limit(enabled=True,value=100)
    limits.store(tmp_path,settings)
    p.event(tmp_path,quotes(T+1,1.30),T+1,"stream")
    r=p.report(tmp_path)
    assert not r["trades"]
    assert sum(x["blocked"] for x in r["rows"])==1
    assert any(x["last_block"]=="limit: open risk" for x in r["rows"])


def test_invalid_settings_prevent_entry_not_exit(tmp_path):
    from app.services import paper_limits as limits
    pending_case(tmp_path)
    path=tmp_path/limits.FILE
    path.write_text("{")
    p.event(tmp_path,quotes(T+1,1.30),T+1,"stream")
    assert not p.report(tmp_path)["trades"]
    other=tmp_path/"exits"
    other.mkdir()
    open_case(other)
    (other/limits.FILE).write_text("{")
    p.event(other,quotes(T+2,1.5),T+2,"stream")
    p.event(other,quotes(T+3,1.5),T+3,"stream")
    assert p.report(other)["trades"][0]["reason"]=="protective stop"


def test_same_event_trade_count(tmp_path):
    from app.services import paper_limits as limits
    pending_case(tmp_path)
    with closing(p.ledger(tmp_path)) as db,db:
        db.execute("""INSERT INTO signals SELECT day,'NDX',style,slot,decided,terms,state
                      FROM signals WHERE symbol='QQQ'""")
    settings=limits.load(tmp_path)
    settings.daily_trades=limits.Limit(enabled=True,value=1)
    limits.store(tmp_path,settings)
    p.event(tmp_path,quotes(T+1,1.30),T+1,"stream")
    r=p.report(tmp_path)
    assert len(r["trades"])==1
    assert sum(x["blocked"] for x in r["rows"])==1


def test_opening_sleep_does_not_skip_first_fallback_or_subscription():
    opening = SESSION.market_open.timestamp()
    assert p.opening_delay(opening-7200) == 60
    assert p.opening_delay(opening-48) == 48
    assert p.opening_delay(opening-.25) == .25
    assert p.opening_delay(opening+1) == 60
    assert p.opening_delay(END+1) == 60


def test_automatic_holdings_are_separate(tmp_path):
    open_case(tmp_path)
    with closing(p.ledger(tmp_path,p.STUDY)) as db,db:
        db.execute("attach database ? as source",(str(tmp_path/p.FILE),))
        db.execute("insert into trials select day,'control',style,slot,entered,terms,marked,net,closed,reason from source.trials")
    view=p.open_holdings(tmp_path,T+4)
    assert [(x["portfolio"],x["symbol"]) for x in view["positions"]]==[("operational","QQQ"),("control","QQQ")]
    with closing(p.ledger(tmp_path)) as db,db:
        db.execute("update trials set reason='unresolved'")
    assert [x["portfolio"] for x in p.open_holdings(tmp_path,T+4)["positions"]]==["control"]
    assert not p.open_holdings(tmp_path,T+86400)["positions"]


@pytest.mark.parametrize("prices,credit,debit",[
    ((100,106,99,105),"nonpositive credit","debit at or above width"),
    ((106,107,99,100),"credit at or above width","debit at or above width"),
    ((98,99,100,101),"nonpositive credit","nonpositive debit"),
])
def test_index_vertical_bounds(prices,credit,debit):
    a,b,c,d=prices
    quotes=[Contract("NDXP  261216C24000000",24000,"call",a,b,.2,T,10),
            Contract("NDXP  261216C24005000",24005,"call",c,d,.2,T,10)]
    audit={}
    assert not screen("NDX",SESSION,T,24000,T,quotes,audit=audit)
    assert audit["candidates"]["bear_call"]=={credit:1}
    assert audit["candidates"]["bull_call"]=={debit:1}


def test_model_exception_remains_distinct(monkeypatch):
    def fail(*args):
        raise ArithmeticError()
    monkeypatch.setattr("app.analytics.session_paper.analyze_spread",fail)
    audit={}
    assert not screen("QQQ",SESSION,T,600,T,books(),audit=audit)
    assert audit["candidates"]["bear_call"]=={"pricing or model exception":1}


@pytest.mark.parametrize("state,expected",[
    ("scan rejected 502 · upstream HTTP 429","HTTP 429"),
    ("unknown upstream detail","ValueError"),
])
def test_missing_qqq_sample_diagnostic(tmp_path,monkeypatch,state,expected):
    import sqlite3
    monkeypatch.setattr(p,"time",type("Clock",(),{"time":lambda:T+80}))
    with closing(sqlite3.connect(tmp_path/"samples.sqlite")) as db,db:
        db.execute("CREATE TABLE samples(slot INTEGER,state TEXT,payload BLOB)")
        db.execute("INSERT INTO samples VALUES(1,?,NULL)",(state,))
    asyncio.run(p.scan(tmp_path,"QQQ",SESSION,1))
    with closing(p.read(tmp_path/p.FILE)) as db:
        assert db.execute("SELECT state FROM scans").fetchall()==[("data unavailable · "+expected,)]
        assert not db.execute("SELECT 1 FROM signals").fetchone()


@pytest.mark.parametrize("selected", ["primary", "control", "challenger"])
def test_managed_single_vote_routing(tmp_path, monkeypatch, selected):
    from app.services import flow_context, flow_pairs, managed_study, profit_review
    from review.managed_agreement import audit

    (tmp_path / "enabled").touch()
    context = dict(at=T+80, days=15, classified=8, qwen_reviewed=15,
                   coverage_flags=9, futures_vs_book="oppose", next_5m_up=13)
    monkeypatch.setattr(flow_context, "evidence", lambda *_: context)
    clock = type("Clock", (), {"time": lambda: T+80})
    monkeypatch.setattr(p, "time", clock)
    monkeypatch.setattr(flow_pairs, "time", clock)
    monkeypatch.setattr(p, "snapshot", lambda *_: (600, T+80, books(T+80)))
    monkeypatch.setattr(profit_review, "review", AsyncMock())
    ask = AsyncMock(side_effect=[{"bear_call": "include" if arm == selected else "skip"}
                                 for arm in managed_study.ARMS])
    monkeypatch.setattr(p.ai, "ask", ask)
    asyncio.run(p.scan(tmp_path, "QQQ", SESSION, int(T)//300))
    assert ask.await_count == 3
    assert len({call.args[1] for call in ask.await_args_list}) == 3
    with closing(p.read(tmp_path / p.STUDY)) as db:
        assert db.execute("SELECT symbol FROM signals").fetchall() == [(selected,)]
    report = audit(tmp_path, DAY)
    assert report["split_with_signal"] == 1
    assert report["signal_mismatches"] == report.get("routing_errors", 0) == 0
    with closing(p.ledger(tmp_path, p.STUDY)) as db, db:
        db.execute("UPDATE signals SET symbol='wrong'")
    assert audit(tmp_path, DAY)["signal_mismatches"] == 2


def test_all_session_fills(tmp_path):
    assert p.filled_sessions(tmp_path)["rows"] == []
    for filename,arms in [(p.FILE,["QQQ","NDX"]),(p.STUDY,["primary","control","challenger"])]:
        with closing(p.ledger(tmp_path,filename)) as db,db:
            for arm in arms:
                for n in range(11):
                    db.execute("INSERT INTO trials VALUES (?,?,?,?,?,?,?,?,?,?)",
                        ("2026-12-31" if n else "2026-12-30",arm,"bull_put",n,T+n,
                         '{"legs":[["A",1]],"cash":30}',T+n,10,T+n+1 if n else None,
                         "target" if n else "unresolved"))
    first = p.filled_sessions(tmp_path)
    assert first["days"] == ["2026-12-31","2026-12-30"]
    assert first["more"] and len(first["rows"]) == 50
    assert {x["portfolio"] for x in first["rows"]} == {"operational","primary","control","challenger"}
    older = p.filled_sessions(tmp_path,offset=50)
    assert not older["more"] and older["rows"] == p.filled_sessions(tmp_path,"2026-12-30")["rows"]
    assert len(older["rows"])==5 and all(x["net"] is None for x in older["rows"])
    assert all(x["status"]=="closed" and x["net"]==10 for x in first["rows"])
