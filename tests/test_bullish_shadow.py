from datetime import date
import sqlite3

import pytest

from app.market_calendar import MarketCalendar, get_market_session
from review import bullish_shadow as b


def trade(spot, net, style="bull_call", symbol="QQQ"):
    return dict(underlying=symbol, style=style, decision_spot=spot, net=net,
                unresolved=False, closed=None if net is None else 1)


@pytest.mark.parametrize("spot,expected", [(99.5, False), (99.49, True), (100, False),
    (0, None), (None, None), (float("nan"), None), (True, None)])
def test_boundary(spot, expected):
    assert b.weak(spot, 100) is expected


def test_realized_and_out_of_scope():
    rows = [trade(99, -50), trade(98, 10, "bull_put"), trade(99, 0, "bear_call"),
            trade(100, 15), trade(97, None), trade(96, 8, symbol="NDXP"),
            trade(None, 2), dict(trade(97, None), unresolved=True)]
    r = b.compare(rows, 100)
    assert (r["delta"], r["avoided"], r["forgone"]) == (40, 50, 10)
    assert r["original"]["net"] == -25 and r["retained"]["rate"] == .5
    assert all(r[k] == 1 for k in ("unknown","pending","pending_skip","non_qqq","unresolved"))


def test_abstention():
    r = b.compare([trade(98, 10)], 100)
    assert r["retained"]["net"] == 0 and r["retained"]["rate"] is None
    assert r["delta"] == -10 and b.compare([], 100)["delta"] is None


@pytest.mark.parametrize("late", [False, True])
def test_prior_holiday(tmp_path, late):
    session = get_market_session(MarketCalendar.NYSE, date(2027,1,4))
    at = session.market_open.timestamp()
    db = sqlite3.connect(tmp_path/"historical-qqq-v1.sqlite")
    db.execute("create table sessions(symbol,day,close,received)")
    db.execute("insert into sessions values('QQQ','2026-12-31',100,?)", (at if late else at-1,))
    db.commit()
    db.close()
    out = b.study(tmp_path,session,at+60,{"primary":[trade(99,-3)]},{"primary":0})
    assert out["prior_available"] != late
    assert out["portfolios"]["primary"]["total"]["delta"] == (None if late else 3)


def test_worker_tracks_open_then_settled(tmp_path, monkeypatch):
    import json
    from review import shadow_engine as engine
    day = date(2026,12,30)
    at = get_market_session(MarketCalendar.NYSE, day).market_open.timestamp()
    monkeypatch.setattr(engine, "RESERVE", 0)
    source = tmp_path/"source"
    source.mkdir()
    with sqlite3.connect(source/"historical-qqq-v1.sqlite") as db:
        db.execute("create table sessions(symbol,day,close,received)")
        db.execute("insert into sessions values('QQQ','2026-12-29',100,?)", (at-60,))
    worker = engine.Engine(source)
    worker.data = {}
    worker.trials = {arm:[] for arm in engine.ARMS}
    monkeypatch.setattr(worker, "evaluate", lambda *args: dict(
        phase="regular", errors={}, portfolios={a:dict(invalid=0) for a in engine.ARMS}))
    for i, value in enumerate((None, -20)):
        worker.trials["primary"] = [trade(99, value)]
        stamp = at+60+15*i
        engine.step(worker,tmp_path,stamp)
        assert json.loads((tmp_path/"status.json").read_text())["bullish_filter"] == stamp
        result = json.loads((tmp_path/f"bullish-filter-{day}.json").read_text())
        assert result["portfolios"]["primary"]["total"]["delta"] == (20 if i else None)
