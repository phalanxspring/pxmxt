import asyncio
from contextlib import closing
from datetime import datetime,timezone
from unittest.mock import AsyncMock

from app.services import flow_context as f,flow_pairs as pairs

KEY=(1,False)
STYLE="bear_call"
LEGS=[["a",1],["b",-1]]


def cases():
    return [(f"2026-12-{i:02}",630,KEY,.001,-.001,.4 if i<7 else None,"coverage")
            for i in range(1,15)]


def test_date_holdout():
    rows=cases()
    assert f.analogues(rows[:11],630,KEY) is None
    assert f.analogues(rows,691,KEY) is None
    stats=f.analogues(rows+rows,630,KEY)
    assert stats["days"]==14 and stats["reversals"]==14
    assert stats["pressure_aligned"]==6
    assert "next_5m_up" not in f.caution(dict(stats,futures_vs_book="unknown"))
    assert f.calibration(rows)["matched"]==2
    assert f.calibration(rows[:12]*2)["matched"]==0


def test_freshness_and_confirmation(tmp_path,monkeypatch):
    for name in ("flow-enabled",f.flow_history.FILE,f.qqq_history.FILE):
        (tmp_path/name).touch()
    now=datetime(2026,12,16,15,30,tzinfo=timezone.utc).timestamp()
    def archive(a,b,day,versions):
        assert day=="2026-12-16"
        return cases()
    monkeypatch.setattr(f,"archive",archive)
    data=dict(at=now,nasdaq=dict(imbalance=.7,spread=.01),
              futures={k:dict(change=-.001,seconds=10) for k in ("/NQ","/ES")})
    assert f.evidence(tmp_path,now+16,data) is None
    assert f.evidence(tmp_path,now-1,data) is None
    assert f.evidence(tmp_path,now,data)["futures_vs_book"]=="oppose"
    del data["futures"]["/ES"]
    assert f.evidence(tmp_path,now,data)["futures_vs_book"]=="unknown"
    data["nasdaq"]["spread"]=0
    assert f.evidence(tmp_path,now,data) is None


def test_three_way_comparison(tmp_path,monkeypatch):
    ask=AsyncMock(side_effect=[{STYLE:"skip"},{STYLE:"include"}])
    monkeypatch.setattr(pairs.ai,"ask",ask)
    monkeypatch.setattr(pairs,"time",type("Clock",(),{"time":lambda:3001}))
    for _ in range(2):
        asyncio.run(pairs.compare(tmp_path,10,"2026-12-16",dict(days=15),
            {STYLE:dict(legs=LEGS)},{STYLE:"include"},"base",dict(ticker="QQQ"),{}))
    assert ask.await_count==2
    assert "qqq_analogues" not in ask.await_args_list[0].args[2]
    assert "qqq_analogues" in ask.await_args_list[1].args[2]
    assert pairs.report(tmp_path)["pending"]==1
    (tmp_path/"samples.sqlite").touch()
    def observed(db,slot):
        t=slot*300+1
        return {"a":(t,1,1.01,2),"b":(t,1.30 if slot==11 else 1.10,1.31 if slot==11 else 1.11,2)}
    monkeypatch.setattr(pairs,"observed",observed)
    pairs.step(tmp_path,datetime.fromtimestamp(3900,timezone.utc))
    result=pairs.report(tmp_path)["groups"][0]
    assert result["changes"]==1 and result["baseline"]==0
    assert result["delta"]==result["shadow_delta"]==11.4
    with closing(pairs.store(tmp_path)) as db:
        assert db.execute("select count(*) from pairs").fetchone()[0]==1


def test_missing_books_and_skew():
    opening={"a":(1,1,1.01,1),"b":(1,1.30,1.31,1)}
    for closing in [{},opening,dict(opening,a=(20,1,1.01,1))]:
        assert pairs.score({STYLE:dict(legs=LEGS,decision="include")},
                           {STYLE:"skip"},opening,closing,0,{})=={}


def test_comparison_range(tmp_path):
    from datetime import date
    import json
    start=date(2026,12,14)
    end=date(2026,12,15)
    assert not pairs.comparison_period(tmp_path,start,end)["groups"]
    with closing(pairs.store(tmp_path)) as db,db:
        for slot,(day,net,c,p,s) in enumerate([
            (start,10,False,True,True),(start,-4,True,True,False),(end,0,True,True,True),
            (end,100,True,True,None),(end,50,False,False,False),
            (date(2026,12,16),200,True,False,True)]):
            style="bull_put" if slot==4 else STYLE
            choice=lambda v:"include" if v else "skip"
            db.execute("INSERT INTO pairs VALUES(?,?,?,?,?,?,?)",
                (slot,str(day),"{}",json.dumps({style:dict(decision=choice(p))}),
                 json.dumps({style:choice(c)}),json.dumps({style:[net,c,p,s]}),
                 json.dumps({style:choice(s)}) if s is not None else None))
    r=pairs.comparison_period(tmp_path,start,end)
    assert r["coverage"]["missing_challenger"]==1 and r["coverage"]["scans"]==5
    g=r["groups"]["all"]
    assert g["matched"]==4 and g["primary"]["rate"]==1/3
    assert g["primary"]["points"]==[["2026-12-14",6],["2026-12-15",6]]
    assert g["control"]["net"]==-4 and g["challenger"]["net"]==10
    assert g["challenger"]["rate"]==.5 and g["control"]["skips"]==2
    assert r["groups"]["bull_put"]["primary"]["rate"] is None
    assert r["groups"]["bull_put"]["primary"]["net"]==0
    one=pairs.comparison_period(tmp_path,start,start)["groups"]["all"]
    assert [v for _,v in one["primary"]["points"]]==[10,6]
