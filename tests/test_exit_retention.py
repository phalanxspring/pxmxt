from datetime import datetime, timedelta, timezone
from decimal import Decimal
import sqlite3

import pytest

from app.analytics import exit_retention as ex
from app.services import exit_study as study
from tests.test_paper_orders import chain, AT
from tests.support.market_quality import valid_underlying_observations


def case(marks,expiry="2026-12-11"):
    return dict(day="2026-12-11",expiry=expiry,maximum=10000,marks=marks,strategy="bear_call",
                terms=dict(ticket=dict(strategy="bear_call",quantity=1),fill_credit="1.033",
                           final_quote=dict(long_strike=102,short_strike=100,opening_fees="3.30")))


def test_first_cross_and_censoring():
    c=case([2500,None,7100,8000,9500,-1200])
    r,h=ex.policies(c,Decimal(103))
    assert r=={"hold":-10000,"15m":7100,"30m":-1200,"60m":None,"25%":2500,"50%":7100,"75%":8000}
    assert h=={"25%":5,"50%":15,"75%":20}
    strict,_=ex.policies(c,Decimal(103),True)
    assert strict["50%"] is None and strict["25%"]==2500


def test_missing_expiration_and_no_target():
    c=case([0,1400,2600])
    r,h=ex.policies(c,None)
    assert r["25%"]==2600 and r["hold"] is None and r["50%"] is None
    assert ex.policies(c,Decimal("101.5"))[0]["75%"]==-5000
    assert ex.policies(c,Decimal("99"))[0]["75%"]==10000


def test_peak_and_paired_coverage():
    cases=[case([6000]*12),case([None]*12),case([4500],expiry="2027-01-15")]
    s=ex.summarize(cases,{"2026-12-11":Decimal("102")})
    assert s["common"]==1 and s["gaps"]==1 and s["profitable_marks"]==s["lost"]==1
    assert s["retained"]==0 and s["rules"][1]["delta"]==160
    assert s["strict"][0]["n"]==2 and s["rules"][4]["paired"]==2
    assert s["matched"][1]["saved"]==1


def test_walk_forward_uses_prior_days_only():
    dates=[str(i) for i in range(6) for _ in range(4)]
    rows=[(dict.fromkeys(ex.RULES,0),{}) for d in dates]
    for d,(r,_) in zip(dates,rows):
        r["30m"]=100 if d!="5" else -2500
    assert ex.walk_forward(dates,rows)==dict(days=6,tested=4,choices={"30m":1},delta=-25)
    assert ex.walk_forward(dates[:20],rows[:20])["tested"]==0
    assert ex.walk_forward([None]*24,rows)["tested"]==0


def qqq(at):
    sample=chain()
    sample=type(sample).model_validate_json(sample.model_dump_json().replace("SPY","QQQ"))
    return sample.model_copy(update={"underlying_symbol":"QQQ","as_of":at,
        "underlying_observations":valid_underlying_observations("QQQ",100.,at),
        "contracts":[q.model_copy(update={"quote_timestamp":at,"contract":q.contract.model_copy(
            update={"underlying_symbol":"QQQ"})}) for q in sample.contracts]})


def test_real_replay_terms_and_exit_costs():
    r=dict(strategy="bull_put",rank=1,net_pop=.7,expected_net_pnl=10,maximum_loss=310,
           legs=[dict(id="P90",side=1),dict(id="P95",side=-1)])
    later=AT+timedelta(minutes=15)
    x=ex.paths(str(AT.date()),[(AT,qqq(AT),[r]),(later,qqq(later),[])])
    c,=x["cases"]
    assert c["terms"]["final_quote"]["opening_fees"]=="3.30"
    assert c["marks"][:2]==[None,None] and c["marks"][2]<-660
    assert ex.policies(c,Decimal("100"))[0]["hold"]==c["maximum"]
    r["maximum_loss"]=600
    assert ex.opening(AT,qqq(AT),[r]) is None
    with pytest.raises(ValueError):
        ex.paths(str(AT.date()),[(AT,qqq(AT),[])]*2)


def test_worker_deduplicates_and_late_close_resolves(tmp_path,monkeypatch):
    now=datetime(2026,12,12,1,tzinfo=timezone.utc)
    with sqlite3.connect(tmp_path/"samples.sqlite") as db:
        db.execute("create table samples(attempted,slot,payload)")
        db.execute("insert into samples values('2026-12-11',1,'x')")
    monkeypatch.setattr(study.study,"paths",lambda *args:dict(attempts=1,cases=[case([2000])]))
    assert study.step(tmp_path,now)==3
    assert study.step(tmp_path,now)==900
    def hold(at):
        return study.report(tmp_path,at)["groups"]["0 DTE"]["rules"][0]["mean"]
    assert hold(now) is None
    with sqlite3.connect(tmp_path/"strike-v1.sqlite") as db:
        db.execute("create table closes(day,price,received)")
        db.execute("insert into closes values('2026-12-11',99,?)",(now.timestamp(),))
    assert hold(now)==100 and hold(now-timedelta(seconds=1)) is None
    with sqlite3.connect(tmp_path/"historical-qqq-v1.sqlite") as db:
        db.execute("create table sessions(day,close,symbol)")
        db.execute("insert into sessions values('2026-12-11',102,'QQQ')")
    assert hold(now) is None
