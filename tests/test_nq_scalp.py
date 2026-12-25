import pytest

from app.analytics.nq_scalp import Quote, Replay, Vertical


def bars(t, price=101, debit=6, at=None):
    def book(bid, ask):
        return Quote(t if at is None else at, bid, ask, 1, 1, True)
    return book(price-.25,price+.25),book(debit+1.5,debit+2),book(2,2.5)


def enter(right="put"):
    put = right == "put"
    engine = Replay(Vertical("/NQH27", 400, right, 99 if put else 105, 89 if put else 115), latency=0)
    for i in range(3):
        event=engine.step(i,*bars(i,99+i if put else 103-i))
    assert event == dict(event="paper entry",credit=5,target=3.5)
    return engine


@pytest.mark.parametrize("right,stop,reverse", [("put",91,100),("call",111,102)])
def test_exits(right,stop,reverse):
    assert enter(right).step(3,*bars(3,stop))["reason"]=="stop"
    assert enter(right).step(3,*bars(3,reverse))["reason"]=="reversal"
    x=enter(right).step(3,*bars(3,debit=3.5))
    assert x["reason"]=="target" and x["net_points"]==.5


def at_minute():
    e=enter()
    for t in range(3,62):
        assert e.step(t,*bars(t))=="holding"
    return e


def test_breakeven_or_extend():
    e=at_minute()
    assert e.step(62,*bars(62,debit=5))=="extended"
    exit=e.step(63,*bars(63,debit=4))
    assert exit["reason"]=="net recovery" and exit["net_points"]==0
    e=at_minute()
    assert e.step(62,*bars(62))["reason"]=="insufficient recovery"
    e=at_minute()
    assert e.step(62,*bars(62,debit=5))=="extended"
    assert e.step(63,*bars(63,price=90))["reason"]=="stop"


def test_timeout_and_gaps():
    e=at_minute()
    for t in range(62,182):
        assert e.step(t,*bars(t,debit=4+((182-t)/120)**2))=="extended"
    assert e.step(182,*bars(182))["reason"]=="hard timeout"
    e=enter()
    assert e.step(3,*bars(3,at=1))=="exit pending"
    assert e.step(4,*bars(4))["reason"]=="feed gap"
    assert e.step(5,*bars(5))=="finished"
    assert enter().step(400)=="unresolved expiry"


def test_stale_and_invalid():
    with pytest.raises(ValueError):
        Vertical("/ESZ26",200,"put",100,90)
    e=Replay(Vertical("/NQZ26",400,"call",110,120))
    for t in range(3):
        assert e.step(t,*bars(t,105-t,at=t-2))=="waiting"
    with pytest.raises(ValueError):
        e.step(2)


def test_first_net_gain_or_flat_even_before_one_minute():
    e=enter()
    assert e.step(3,*bars(3,debit=4.25))=="holding"
    result=e.step(4,*bars(4,debit=3.99))
    assert result["reason"]=="net profit" and result["net_points"]==pytest.approx(.01)
    assert enter().step(3,*bars(3,debit=4))["reason"]=="net recovery"

def test_late_exit_can_lose_and_cannot_reopen():
    from dataclasses import replace
    e=Replay(Vertical("/NQH27",400,"put",95,85))
    for i in range(3):
        event=e.step(i,*bars(i,99+i))
    assert event=="entry pending"
    assert e.step(2.25,*bars(2.25,102))["credit"]==5
    assert e.step(2.5,*bars(2.5,103,3.75))=="exit pending"
    f,s,l=bars(2.75,103,5)
    assert e.step(2.75,f,replace(s,bid_size=0),l)=="exit pending"
    exit=e.step(3,*bars(3,103,5))
    assert exit["reason"]=="net profit" and exit["net_points"]==-1 and exit["delay"]==.5
    assert e.step(4,*bars(4))=="finished"


def test_unsynchronized_quotes_do_not_fill():
    from dataclasses import replace
    e=enter()
    f,s,l=bars(3,101,3)
    assert e.step(3,f,s,replace(l,at=2.6))=="exit pending"
    assert e.step(3.1,f,replace(s,at=2.5),l)=="exit pending"
    assert e.step(4,*bars(4))["reason"]=="unsynchronized"
