from datetime import datetime
import json
from zoneinfo import ZoneInfo

import pytest

from app.services import shadow_board as b
from review import profit_shadow, regime_shadow, qwen_attribution

NOW = datetime(2026,12,31,17,tzinfo=ZoneInfo("America/New_York"))
DAY = "2026-12-31"


def test_period_and_gate():
    rows = [b.sample(1, -1, 1, 2)]*19 + [b.sample(1, 1, 1, 0, False),None]
    p = b.summarize("profit","fixed_100", rows,5)
    assert p["evidence"] == 19 and p["days"] == 4 and p["delta"] == 6
    assert p["state"] == "Collecting"
    assert b.summarize("profit","fixed_100",rows+rows[:1],5)["state"] == "Review only"
    assert b.summarize("regime","strike",rows*2,5)["state"] == "Evidence only"
    with pytest.raises(ValueError):
        b.sample(1, 3, 4, 9)


def test_actual_retention_schema_and_clock(monkeypatch,tmp_path):
    monkeypatch.setattr(b,"ROOT",tmp_path)
    rows = [dict(entered=10,closed=20,net=110,risk=200),dict(entered=30,closed=40,net=-99,risk=100)]
    data = profit_shadow.study(DAY,NOW.timestamp(),True,{a:rows for a in b.ARMS},{},[])
    path=tmp_path/f"profit-{DAY}.json"
    path.write_text(json.dumps(data))
    def result(now):
        return b.load("operational",20,now)["groups"]["profit"]
    assert result(NOW.replace(hour=15))["rows"][1]["delta"] is None
    r=result(NOW)["rows"][1]
    assert (r["base"],r["alternative"],r["delta"],r["evidence"]) == (11,110,99,1)
    path.write_text(json.dumps(dict(data,closed=False)))
    assert result(NOW)["invalid"] == 1 and result(NOW)["rows"][1]["delta"] is None


def test_regime_and_forecast():
    p=regime_shadow.portfolio("control",[],{},{},{},{})
    p["stops"]={"bull_call":{"rules":{"adaptive":{"one_second":dict(n=2,original=-1,alternative=3,delta=4)}}}}
    doc=dict(portfolios=dict(control=p),forecasts=dict(n=3,baseline_brier=.25,reversal_brier=.215))
    rows=b.extract("regime",doc,"control")
    assert rows["adaptive"][3] == 4
    assert b.summarize("regime","analogues",[rows["analogues"]],5)["delta"] == pytest.approx(.035)


def test_qwen_and_put():
    value=qwen_attribution.compare([(-10,False),(5,False)])
    item=dict(veto=value,joint=value)
    doc=dict(reviewers=dict(primary=item,challenger=item),strategy=value,
             case_gaps={},receipt_gaps=dict(control=0,primary=1))
    rows=b.extract("qwen-attribution",doc,"primary")
    assert rows["primary_veto"][3]==5 and "execution" not in rows
    path=dict(state="selected",second_marks=dict(fixed=dict(net=2,state="observed"),
                                                  adaptive=dict(net=1,state="observed")))
    assert b.extract("put-recovery",dict(paths=[path],paired=1),"primary")["adaptive"][3]==-1
