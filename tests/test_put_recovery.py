import numpy as np
import pytest
from app.analytics.session_paper import Contract
from review import put_recovery as p


def quote(k,bid,size=5,t=10):
    return Contract("QQQ   261231P"+str(k*1000).zfill(8),k,"put",bid,bid+.02,.3,t,size)


def test_net_cost_and_depth():
    a,b=quote(655,1.42),quote(646,.20)
    idea=p.economics(a,b,660,3600,5)
    assert idea["gross"]==600 and idea["risk"]==3933
    assert idea["gain"]==567 and 0<idea["pop"]<1
    assert p.economics(a,b,660,3600,6) is None
    assert p.economics(b,a,660,3600,1) is None
    idea["at"]=10
    assert p.mark(idea,a,b,11) is None
    assert p.mark(idea,quote(655,1,t=11),quote(646,.2,t=11),11)==157
    assert p.mark(idea,quote(655,1,t=11),quote(646,.2,4,11),11) is None


def test_no_future_paths():
    b=np.array([[0,100,101,90,95,0],[300,100,101,91,99,0]])
    assert p.paths([b]*39+[b+600],600,1200,900,100) is None
    sample=p.paths([b]*40,600,1200,900,100)
    result=p.distribution(sample,95,90,50,1)
    assert result["touch"]==1 and result["finish_positive_after_touch"]==1
    assert result["mean_net"]==50
    assert p.distribution(sample,89,88,10,1)["finish_positive_after_touch"] is None


def test_recovery_is_not_fill():
    x=dict(at=10,risk=4000,gain=600)
    assert p.trajectory(x,[],60)["underwater"] is None
    points=[(11,-200),(15,-1100),(22,50)]
    a=p.trajectory(x,points,60)
    assert a["low"]==-1100 and a["recovery_seconds"]==11
    assert a["reason"]=="loss" and a["next_mark"] is None
    assert p.trajectory(x,points,20)["recovery_seconds"] is None


def test_no_promotion_on_negative_history():
    a,b=quote(655,1.42),quote(646,.20)
    puts={a.name:a,b.name:b}
    good=(np.full(100,654),np.full(100,660))
    out,state=p.select(puts,660,10,610,good)
    assert state=="selected" and out["risk"]<=4000 and out["quantity"]==5
    bad=(good[0],np.array([600]*9+[660]*91))
    out,state=p.select(puts,660,10,610,bad)
    assert state=="rejected_observation"
    assert p.select(puts,660,10,610,None)==(None,"short_history")


def test_fresh_exit_only():
    x=dict(at=10,risk=4000,gain=600)
    points=[(11,-1100,10.8),(12,-800,11),(13,-900,12.7)]
    out=p.follow(x,[],points,60)
    assert out["second_marks"]["fixed"]["net"]==-900
    assert p.follow(x,[],points[:2],60)["second_marks"]["fixed"]["state"]=="unpriced"


def test_one_second_depth():
    import json
    x=dict(at=10,short=655,long=646,sell="s",buy="b",gross=600,quantity=5,costs=33)
    raw=(11.5,json.dumps({"s":[11.2,1,1.02,5,5],"b":[11.3,.2,.22,5,5]}),"[]")
    assert p.second_mark(x,11,raw)[1]==157
    assert p.second_mark(x,11,(*raw[:2],'["s"]')) is None
    assert p.second_mark(dict(x,quantity=6),11,raw) is None
