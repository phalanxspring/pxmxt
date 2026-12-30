from datetime import date, datetime
import numpy as np
import pytest

from review import qqq_context as c, qqq_allocation as a


def test_breadth_prefix_only():
    basket=np.tile(np.arange(1.,14),(100,1))
    q=np.zeros((13,6))
    before=c.breadth(q,basket)
    assert before[6][0]==1
    basket[:,6:]=np.nan
    assert c.breadth(q,basket)=={6:before[6]}
    assert not c.breadth(q,basket[:-1])


def test_futures_contiguous_and_bounded():
    series={i*300:(i+1,10) for i in range(5)}
    pair=(series,series.copy())
    wanted=c.future_features(pair,900)
    assert wanted==pytest.approx([np.log(4)]*2)
    series[1200]=(999,1)
    assert c.future_features(pair,900)==wanted
    del series[600]
    assert c.future_features(pair,900) is None


def test_matched_folds():
    h={str(i):np.array([[j*300,100,101,99,100.4,1] for j in range(12)],float) for i in range(100,162)}
    extra={d:{6:[1,2]} for d in h}
    extra.pop("101")
    x,y=c.matched(h,extra)
    assert set(x)==set(y)=={("161",6)}
    h["161"][6:,4]=95
    u,v=c.matched(h,extra)
    for old,new in ((x,u),(y,v)):
        assert old["161",6][0]["vol"]==new["161",6][0]["vol"]
        assert old["161",6][1]!=new["161",6][1]
    assert c.compare(h,{})["metrics"]=={}


T=datetime(2026,12,28,11,tzinfo=a.edge.ET).timestamp()


def trade(offset=0):
    return dict(day="2026-12-28",entered=T+offset,closed=T+offset+60,risk=200,
                net=-160,slot=1,style="example",cost=3,legs=1,x={},
                contract=dict(spot=670,cash=-150,
                              legs=[dict(kind="call",strike=670,iv=.22,units=100)]))


def test_common_shock_and_greeks():
    r=trade()
    mirror=dict(r,contract=dict(spot=670,cash=150,
                legs=[dict(kind="call",strike=670,iv=.22,units=-100)]))
    result=a.snapshot([r,mirror],T,670)
    assert result["gross"]==400
    for k in ["delta","vega","gamma","worst_loss"]:
        assert abs(result[k])<1e-8


def test_loss_budget_causal_and_daily():
    r=trade()
    next_day=dict(trade(86400),day="2026-12-29")
    assert a.simulate([r,trade(61),next_day],350,True)["kept"]==2
    assert a.simulate([r,trade(61),next_day],350,False)["kept"]==3
    assert a.simulate([r,trade(1)],350)["kept"]==1
    assert a.simulate([r,trade(60)],350)["kept"]==2
    assert a.simulate([dict(r,net=999),trade(60)],350,True)["kept"]==2
    assert a.simulate([dict(r,net=999),trade(1)],350,True)["kept"]==1
    assert a.simulate([],350)["net"] is None


def test_date_limits(tmp_path):
    with pytest.raises(ValueError):
        a.study(tmp_path,date.min,date.max)
    with pytest.raises(ValueError):
        c.study(tmp_path,date.max)


def test_viewer_data_is_inert():
    from review.qqq_risk_view import render
    report=render({"name":"</script><img>"},{})
    assert "<img>" not in report and "default-src 'none'" in report
    with pytest.raises(ValueError):
        render({},{"n":float("nan")})
