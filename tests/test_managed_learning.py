from app.analytics.managed_learning import confidence,learn,weights
from app.services.managed_study import ARMS


def test_paired_learning():
    assert confidence([2]*20)["low"] is None
    assert weights([(4,2,1)]*19)==(1/3,)*3
    history=[(10+i%3,0,-5) for i in range(60)]
    result=learn(history,ARMS)
    assert result["walk"]["days"]==40
    assert result["status"]=="adaptive shadow"
    assert result["weights"]["primary"]>result["weights"]["control"]
    assert result["intervals"][0]["low"]>0
    assert learn(history[:59],ARMS)["status"]=="collecting"
    assert learn(history+[(0,0,0)]*20,ARMS)["status"]=="equal weights"


def test_walk_forward_no_same_day_use():
    rows=[(10,2,0)]*20
    value=(0,30,-10)
    expected=sum(w*v for w,v in zip(weights(rows),value))-20/3
    result=learn(rows+[value,(0,0,0)],ARMS)
    assert result["walk"]["mean"]==round(expected/2,2)
