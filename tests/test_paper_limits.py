from contextlib import closing
import json

from app.services import paper_limits as limits, session_paper as paper

DAY="2026-12-16"


def trade(db,symbol,style,slot,net=None,day=DAY):
    closed=slot if net is not None else None
    db.execute("INSERT INTO trials VALUES(?,?,?,?,?,?,?,?,?,?)",
               (day,symbol,style,slot,slot,json.dumps({"risk":60}),None,net,closed,
                "stop" if closed else None))


def test_exposure_and_direction(tmp_path):
    with closing(paper.ledger(tmp_path)) as db:
        trade(db,"QQQ","bull_put",1)
        def check(ticker,style,**options):
            return limits.evaluate(db,DAY,ticker,style,40,options,False)
        assert check("NDX","long_call",correlated=9999)=="correlated"
        assert check("NDX","long_call",correlated=10000) is None
        assert check("NDX","bear_call",correlated=1) is None
        assert check("QQQ","bull_call",correlated=1) is None
        assert check("NDX","bear_call",open_risk=9999)=="open_risk"
        assert check("NDX","bear_call",open_risk=10000) is None
        trade(db,"NDX","bull_call",2)
        assert check("QQQ","long_call",correlated=15000)=="correlated"


def test_stops_stay_tripped_until_next_day(tmp_path):
    with closing(paper.ledger(tmp_path)) as db:
        def check(day=DAY,**options):
            return limits.evaluate(db,day,"QQQ","bear_call",40,options,False)
        for i,net in enumerate([-10,0,-20],1):
            trade(db,"NDX","long_put",i,net)
        assert check(loss_streak=2) is None
        assert check(daily_trades=3)=="daily_trades"
        trade(db,"QQQ","long_call",4,-5.01)
        trade(db,"NDX","long_call",5,50)
        assert check(loss_streak=2)=="loss_streak"
        assert check(daily_loss=3501)=="daily_loss"
        assert check(daily_loss=3502) is None
        assert check("2026-12-17",loss_streak=1,daily_trades=1,daily_loss=1) is None


def test_comparison_isolation(tmp_path):
    with closing(paper.ledger(tmp_path,paper.STUDY)) as db:
        trade(db,"control","long_call",1,-25)
        for arm in ("primary","challenger","control"):
            result=limits.evaluate(db,DAY,arm,"long_call",30,dict(daily_loss=100),True)
            assert result==("daily_loss" if arm=="control" else None)


def test_session_overlay(tmp_path):
    path=tmp_path/f"operational-limits-{DAY}.json"
    caps=dict(daily_loss=15000,open_risk=50000,loss_streak=3,daily_trades=20,correlated=30000)
    path.write_text(json.dumps(dict(revision=0,**{k:dict(enabled=True,value=v) for k,v in caps.items()})))
    assert limits.operational_limits(tmp_path,DAY)==caps
    with closing(paper.ledger(tmp_path)) as db:
        def gate(day=DAY,managed=False):
            return limits.block(tmp_path,db,day,"Primary" if managed else "QQQ","bull_put",501,managed)
        assert gate()=="limit: open risk"
        assert gate(managed=True) is None
        assert gate("2026-12-15") is gate("2026-12-17") is None
        assert limits.load(tmp_path).active()=={}
        path.write_text("{}")
        assert gate()=="limit: settings or metrics unavailable"
        assert gate(managed=True) is None
