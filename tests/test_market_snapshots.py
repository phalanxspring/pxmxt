from datetime import datetime
import pytest
from app.services import market_snapshots as s
from app.market_time import EXCHANGE_TIMEZONE


def at(clock,day="2026-12-16"):
    return datetime.fromisoformat(day+"T"+clock).replace(tzinfo=EXCHANGE_TIMEZONE)


@pytest.mark.parametrize("clock,phase",[("03:59",None),("04:00","Premarket"),("09:30","Regular"),
                                      ("16:00","After hours"),("20:00",None)])
def test_window(clock,phase):
    key = s.window(at(clock))
    assert (key and key[1])==phase
    assert not s.window(at(clock,"2026-12-25"))
    assert not s.window(at(clock,"2026-12-19"))


def test_early_close_and_dst():
    assert s.window(at("13:00","2026-11-27"))[1]=="After hours"
    assert s.window(at("09:30","2026-06-25"))[1]=="Regular"
    with pytest.raises(ValueError):
        s.window(datetime(2026,4,1))


def sample(root,clock,mark=100,omit=()):
    now = at(clock)
    t = now.timestamp()
    calls = []
    def lookup(names):
        calls.append(names)
        return {x:dict(symbol=x,realtime=True,quote=dict(bidPrice=mark-1,askPrice=mark+1,
            quoteTime=t*1000,totalVolume=30)) for x in names if x not in omit}
    s.step(root,now,lookup,lambda:t)
    return calls


def test_slots(tmp_path):
    assert len(set(s.BASKET))==160
    assert not sample(tmp_path,"02:30:21")
    assert not sample(tmp_path,"09:00:05")
    assert sample(tmp_path,"09:00:20")==list(s.BATCHES)
    assert not sample(tmp_path,"09:00:33")
    sample(tmp_path,"09:25:21",101)
    sample(tmp_path,"09:30:21")
    sample(tmp_path,"09:55:21",99)
    sample(tmp_path,"19:30:21")
    sample(tmp_path,"19:55:21",101,["QQQ"])
    day="2026-12-16"
    assert s.signals(tmp_path,day,day)=={(day,"09:25"):1,(day,"09:55"):0}
    assert [r[:5] for r in s.report(tmp_path)["rows"]]==[
        ("Premarket",2,320,0,0),("Regular",2,320,0,0),("After hours",2,319,0,1)]


def test_validation():
    q = dict(bidPrice=1,askPrice=2,quoteTime=300000)
    item = dict(quote=q,symbol="QQQ",realtime=True)
    assert not s.clean(item,"XXX",320,300)
    assert s.clean(item,"QQQ",320,300)["fresh"]
    assert not s.clean(item,"QQQ",340,300)["fresh"]
    assert not s.clean(dict(item,realtime=False),"QQQ",320,300)["fresh"]
    assert not s.clean(item,"QQQ",299,0)
    assert not s.clean(item,"QQQ",600,600)["fresh"]
    for invalid in (3,float("nan"),True,0):
        q["bidPrice"]=invalid
        assert not s.clean(item,"QQQ",320,300)


def test_failure_budget(tmp_path):
    def broken(names):
        raise TimeoutError()
    now=at("10:00:25")
    s.step(tmp_path,now,broken,now.timestamp)
    assert not sample(tmp_path,"10:00:30")
    row, = s.report(tmp_path)["rows"]
    assert row[4]==160 and row[-1]==2
    assert len(sample(tmp_path,"10:05:25"))==2


@pytest.mark.parametrize("day,clock,target",[
    ("2026-12-27","20:00","2026-12-28"),("2026-12-28","03:59","2026-12-28"),
    ("2026-12-24","20:00",None),("2026-12-26","03:00",None),
    ("2026-12-18","21:00",None),("2026-06-14","20:00","2026-06-15")])
def test_extended_basket(day,clock,target):
    key=s.window(at(clock,day),True)
    assert (key and key[:2])==((target,"Overnight") if target else None)


def test_overnight_budget(tmp_path):
    (tmp_path/"extended-hours").touch()
    assert sample(tmp_path,"02:30:21")==list(s.BATCHES)
    assert not sample(tmp_path,"02:30:45")
    assert s.report(tmp_path)["rows"][0][:5]==("Overnight",1,160,0,0)


@pytest.mark.parametrize("day,clock,phase",[
    ("2026-12-27","17:59",None),("2026-12-27","18:00","After hours"),
    ("2026-12-27","22:00","Overnight"),("2026-12-28","04:00","Premarket"),
    ("2026-12-28","09:30","Regular"),("2026-12-28","17:00",None),
    ("2026-12-25","10:30",None),("2026-12-26","21:00",None),
    ("2026-12-24","14:30",None),("2026-06-14","18:00","After hours")])
def test_futures_hours(day,clock,phase):
    from app.services import extended_sessions as f
    key=f.window(at(clock,day))
    assert (key and key[1])==phase


def test_futures_dedup(tmp_path):
    from app.services import extended_sessions as f
    now=at("21:00:10","2026-12-27")
    calls=[]
    def observe():
        calls.append(True)
        return {"/NQ":dict(status="fresh",at=now.timestamp()),"/ES":dict(status="fresh",at=now.timestamp()-12)}
    for _ in range(2):
        f.scheduled(tmp_path,now,observe)
    assert len(calls)==1
    assert f.report(tmp_path)[0][:6]==("2026-12-28","Overnight",1,1,0,0)
