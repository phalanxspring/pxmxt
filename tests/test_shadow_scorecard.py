import json
from datetime import date, timedelta

import pytest

from review import shadow_scorecard as sc


DAY = date(2026, 12, 29)
CLOSE = sc.get_market_session(sc.MarketCalendar.NYSE, DAY).market_close


def sample(folder, *, gap=False, wrong=False, day=DAY):
    close = sc.get_market_session(sc.MarketCalendar.NYSE, day).market_close
    recorded = dict(accepted=1, closed=1, wins=0, net=-5, stressed=-9)
    skipped = dict(accepted=0, closed=0, wins=0, net=None, stressed=None)
    hit = dict(n=1, original=-5, alternative=2, delta=7, stressed_delta=5)
    stops = dict(verified=1, unobserved=0, seconds=dict(valid=5),
                 rules=dict(adaptive=dict(triggered=1, by_delay={"1": None if gap else hit})))
    p = dict(invalid=0, execution=dict(recorded=recorded, half_target=skipped, buffered=recorded),
             allocation={f"{kind}_{cap}": recorded for kind in ("fixed", "adaptive") for cap in sc.CAPS},
             adaptive=dict(closed=stops))
    v = dict(scored=1, forecasts=[dict(slot=1, realized_bp=3, vol_bp=2, base_bp=5)],
             baseline_mae=2, model_mae=1)
    s = dict(day=str(day), phase="closed", at=close.timestamp()+61, errors={}, volatility=v,
             portfolios=dict.fromkeys(sc.PORTFOLIOS, p))
    ledger = dict(closed=1, coverage=dict(closed=1), recorded_wins=0,
                  recorded_net=-4 if wrong else -5, **stops)
    actual = dict(day=str(day), close=close.isoformat(), portfolios=dict.fromkeys(sc.PORTFOLIOS, ledger))
    (folder/f"{day}.json").write_text(json.dumps(s))
    (folder/f"close-{day}.json").write_text(json.dumps(actual))


def report(folder):
    return sc.build(folder, folder, DAY, DAY, CLOSE+timedelta(minutes=2))


def test_matched(tmp_path):
    sample(tmp_path)
    result = report(tmp_path)["summary"]
    assert len(result) == 25
    assert not any(r["review"] for r in result.values())
    assert result["QQQ volatility"]["mean"] == 1
    assert result["QQQ volatility"]["stress"] is None
    for arm in sc.PORTFOLIOS:
        assert result[arm+" execution half_target"]["mean"] == 5
        assert result[arm+" adaptive 1s"]["stress"] == 5
        assert result[arm+" allocation 500"]["mean"] == 0


def test_gap(tmp_path):
    sample(tmp_path, gap=True)
    rows = report(tmp_path)["summary"]
    assert rows["primary adaptive 1s"]["mean"] is None
    assert rows["primary execution buffered"]["sessions"] == 1


def test_mismatch(tmp_path):
    sample(tmp_path, wrong=True)
    assert list(report(tmp_path)["summary"]) == ["QQQ volatility"]


def test_final_only(tmp_path):
    sample(tmp_path)
    assert not sc.build(tmp_path, tmp_path, DAY, DAY, CLOSE)["days"]
    assert "gap" in sc.build(tmp_path, tmp_path, DAY, DAY, CLOSE+timedelta(seconds=60))["days"][str(DAY)]
    (tmp_path/f"{DAY}.json").write_text('{"phase":"closed","phase":"regular"}')
    assert "gap" in report(tmp_path)["days"][str(DAY)]


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), True, "2", None])
def test_invalid(bad):
    with pytest.raises(ValueError):
        sc.number(bad)


def test_review_requires_coverage(tmp_path):
    start = DAY-timedelta(days=40)
    for i in range(41):
        day = start+timedelta(days=i)
        if sc.get_market_session(sc.MarketCalendar.NYSE, day):
            sample(tmp_path, day=day)
    def read():
        return sc.build(tmp_path, tmp_path, start, DAY, CLOSE+timedelta(minutes=2))["summary"]
    assert read()["control adaptive 1s"]["review"]
    assert not read()["control execution half_target"]["review"]
    sample(tmp_path, gap=True)
    assert not read()["control adaptive 1s"]["review"]
