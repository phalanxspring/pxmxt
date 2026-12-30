from datetime import date
from contextlib import closing
import pytest

from review import qqq_nested as n


def pair():
    return [dict(style="bear_call", net=2000, sides=4, ev=10, buffer=1),
            dict(style="bull_put", net=-1000, sides=4, ev=0, buffer=-1)]


def test_stress_and_abstention():
    x = pair()
    report = n.summarize([(x, x[:1]),(x,[])])
    assert report["stress"]["0"] == dict(net=20,control=20,delta=0)
    assert report["stress"]["1"] == dict(net=16,control=4,delta=12)
    assert report["avoided_losses"] == report["missed_profits"] == 20
    assert report["cost_headroom_cents"] == 5
    assert report["cash_days"] == 1
    assert n.summarize([(x,[])])["pnl_per_entry"] is None
    assert n.summarize([]) is None
    assert n.drawdown([100,-200,500,-100]) == 2


def test_signal_only_and_history_floor():
    x = pair()
    for rule in ("positive_ev", "cost_buffer"):
        assert n.select(x,rule,set()) == x[:1]
        changed = [dict(row,net=-row["net"]) for row in x]
        assert n.select(changed,rule,set()) == changed[:1]
    assert not n.fit([pair()]*19)
    assert not n.fit([pair()*10]*2)
    assert n.fit([pair()]*20)=={"bear_call"}
    assert n.choose([pair()]*20) == "positive_ev"
    assert n.choose([[dict(r, net=200) for r in x]]*20)=="cash"
    with pytest.raises(ValueError):
        n.choose([x]*19)


def test_never_see_outer_block():
    dates = list(range(30))
    samples = {day:pair() for day in dates}
    initial = n.walk(dates,samples)
    assert initial["out_of_sample"]["sessions"] == 10
    assert initial["folds"][0]["rule"] == "positive_ev"
    for day in dates[20:]:
        samples[day][0]["net"] = -100000
    changed = n.walk(dates,samples)
    assert changed["folds"][0]["rule"] == initial["folds"][0]["rule"]
    assert changed["folds"][0]["results"]["stress"]["0"]["net"] < 0
    assert changed["folds"][1]["rule"] == "cash"


def test_gaps_not_compressed():
    dates = list(range(30))
    samples = {day:pair() for day in dates if day!=22}
    result = n.walk(dates,samples)
    assert [r["status"] for r in result["folds"]]==["test gap","training gap"]
    assert result["out_of_sample"] is None
    assert result["minimum_more_for_first_block"] == 20
    assert n.walk(dates[:2],samples)["minimum_more_for_first_block"] == 23
    assert not n.walk(dates[:24],samples)["folds"]


def test_authorized_window(tmp_path):
    with pytest.raises(ValueError):
        n.run(tmp_path,n.CUTOFF,date(2026,12,30))
    assert n.run(tmp_path,n.CUTOFF,n.CUTOFF)["primary"]["status"]=="missing ledger"


def test_real_receipt_validation(tmp_path,monkeypatch):
    from test_paper_lab import seed, scan_evidence
    from test_session_paper import DAY,p
    monkeypatch.setattr(scan_evidence,"RESERVE",0)
    seed(tmp_path)
    result = n.run(tmp_path,DAY,DAY)["QQQ"]
    assert result["matched_days"] == 1
    assert result["descriptive_only"]["all"]["stress"]["0"]["net"] == 11.4
    with closing(p.ledger(tmp_path)) as db, db:
        db.execute("UPDATE trials SET net=net+1")
    rejected = n.run(tmp_path,DAY,DAY)["QQQ"]
    assert rejected["excluded_dates"] == 1
    assert rejected["descriptive_only"]["all"] is None


def test_same_count_matches_day_and_leg_count():
    one = dict(pair()[0],sides=2,net=10000)
    a = pair()+[one]
    b = [dict(pair()[0],net=-4000)]
    result = n.thinning([(a,a[:1]),(b,[])])
    assert result == dict(expected_net=5,activity_effect=-65,selection_effect=15)
    assert n.thinning([(a,a)])["selection_effect"]==0
    assert n.thinning([(a,[])]) is None
    with pytest.raises(ValueError):
        n.thinning([(a,[one,one])])
