from datetime import date
import numpy as np
import pytest
from review import qqq_forecast as f


def history():
    return {f"{i:03}":np.array([[j*300,100,101,99,100.3,10] for j in range(12)],float)
            for i in range(62)}


def test_no_lookahead():
    h=history()
    a=f.walk(h)
    assert len(a)==2 and ("059",6) not in a
    h["060"][6:,4]=105
    h["060"][6:,3]=100.1
    h["061"][:,:]=0
    del h["061"]
    b=f.walk(h)
    left,y0,z0=a["060",6]
    right,y1,z1=b["060",6]
    assert y0!=y1 and z0!=z1
    for k in left:
        np.testing.assert_equal(left[k],right[k])


def test_short_days_not_mixed():
    h=history()
    h["060"]=h["060"][:-1]
    assert len(f.walk(h))==1


def test_reversal_direction_and_flat_exclusion():
    X=np.zeros((60,4))
    Y=np.tile([.99,1.001,.002],(60,1))
    assert f.predict(np.zeros(4),X,Y)["reversal"] is None
    assert f.predict(np.array([.005,0,0,0]),X,Y)["reversal"]==1
    assert f.predict(np.array([-.005,0,0,0]),X,Y)["reversal"]==0


def test_loss_weighting():
    p=dict(vol=2,baseline_vol=1,persistence=1,reversal=.5,baseline_reversal=.25)
    result=f.validate({("a",1):(p,2,1),("a",2):(p,2,1),("b",1):(p,6,0)})
    assert result["volatility"]["model"]==2
    assert result["reversal"]["model"]==.25
    assert result["reversal"]["improvement_interval"] is None


def test_scoring_does_not_read_outcomes():
    row=dict(day="2026-12-28",entered=1798470000,net=100,risk=150,legs=2,style="bear_call",
             x=dict(legs=[["QQQ   261228C00680000",1],["QQQ   261228C00678000",-1]],
                    ivs=[.2,.2],cash=45,opening_cost=3.3,target=20,spot=670))
    p=dict(direction=-.004,reversal=.7,vol=30,moves=np.array([[.999,1.001]]))
    s=f.score(row,p,6)
    assert s["combined"]<0<s["cost"]
    row.update(net=-100,cost=200)
    assert f.score(row,p,6)==s
    assert f.score(row,dict(p,direction=.004),6)["combined"]>0
    assert f.score(row,p,10)["combined"]<s["combined"]


def test_standalone_rank_and_no_trade():
    a=dict(slot=1,net=20,legs=2,style="a",cost=.2,volatility=-.4,combined=-.6)
    b=dict(a,style="b",net=-4,cost=.1,volatility=-.1,combined=-.2)
    rows=[b,a,dict(a,slot=2)]
    assert f.select(rows,"combined")==[]
    m=f.paired_ranks(rows)
    assert m["combined"]["changed"]==1 and m["combined"]["net"]==-4
    assert m["cost"]["n"]==1 and m["cost"]["net"]==20
    assert f.metrics([])["net"] is None


def test_cutoff(tmp_path):
    with pytest.raises(ValueError):
        f.study(tmp_path,date(2026,12,28),date(2026,12,30))
