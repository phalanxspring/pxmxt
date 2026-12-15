import asyncio
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import sqlite3

import pytest

from app.api.auth import get_current_user
from app.main import app
from app.services import ai_research as ai, ai_backfill as bf, shadow as sh, ticket_broker
from app.services.qqq_research import encode
from tests.test_ai_research import AT, payload
from tests.test_hosted import public


def samples(root, at=AT):
    frames = {}
    with closing(sqlite3.connect(root/"samples.sqlite")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS samples(slot INTEGER PRIMARY KEY,payload BLOB)")
        for i in range(6):
            t = at+timedelta(minutes=i*5)
            slot = int(t.timestamp())//300
            d = payload(t)
            d["forecasts"][1]["strategy"] = "long_put"
            d.update(model="BS-v1", prior_slot=slot-1,
                     marks=[dict(rank=1, midpoint_pnl=-2), dict(rank=2, midpoint_pnl=3)])
            d["chain"]["contracts"].append(dict(d["chain"]["contracts"][0],
                contract=dict(contract_symbol="OTHER")))
            d["forecasts"][1]["legs"][0]["id"] = "OTHER"
            db.execute("INSERT INTO samples VALUES(?,?)", (slot, encode(d)))
            day, body = sh.frame(d, slot)
            frames[slot] = dict(json.loads(body), day=day)
    return frames


def test_clusters_and_filters(tmp_path):
    frames = samples(tmp_path)
    memory = sh.train(frames)
    assert len(memory) == 2
    assert all(v["total"] == v["days"] == v["matched"] == 1 for v in memory.values())
    slot = min(frames)+3
    assert sh.regime(frames, slot) == ("open", "flat", "low")
    assert sh.regime(frames, slot-1) is None
    frames[slot]["spot"] *= 1.01
    assert sh.regime(frames, slot) == ("open", "up", "high")
    frames[slot]["at"] += 40
    assert sh.regime(frames, slot) is None


@pytest.mark.parametrize("days,coverage,risk,move", [
    (19, 1, 100, False), (20, .79, 100, False), (20, .8, 120, False), (20, .8, 100, True)])
def test_bounded_challenger(tmp_path, days, coverage, risk, move):
    frames = samples(tmp_path)
    memory = sh.train(frames)
    slot = min(frames)+3
    frames[slot]["rows"][1]["loss"] = risk
    for stats in memory.values():
        stats.update(days=days, coverage=coverage, se=.001)
    frozen = sh.dump(frames)
    rows = sh.predict(frames, slot, memory)["rows"]
    assert [r["shadow"] for r in rows] == ([2, 1] if move else [1, 2])
    assert sh.dump(frames) == frozen


def test_no_leakage(tmp_path):
    frames = samples(tmp_path)
    samples(tmp_path, AT+timedelta(days=1))
    with closing(sh.ledger(tmp_path)) as db:
        sh.ingest(tmp_path, db)
        assert sh.history(db, "2026-12-14") == {}
        assert sh.history(db, "2026-12-15") == frames
        assert sh.ingest(tmp_path, db)
        assert db.execute("SELECT count(*) FROM frames").fetchone()[0] == 12


def test_decision_separation(tmp_path):
    frames = samples(tmp_path)
    slot = min(frames)+3
    f = frames[slot]
    body = dict(rows=f["rows"], pick=2, model="test", at=(AT+timedelta(minutes=15)).isoformat())
    key = f"review-{slot}"
    ai.write(tmp_path, dict(key=key, kind="review", slot=slot), body, f["at"]+2)
    with closing(bf.connect(tmp_path)) as db, db:
        bf.enqueue(db, "qqq", key, f["at"], {})
        bf.enqueue(db, "private", key, f["at"], {})
    bf.finish(tmp_path, "qqq", key, dict(body, pick=0), f["at"]+600)
    assert len(sh.decisions(tmp_path, frames, f["at"]+500)) == 1
    picks = sh.decisions(tmp_path, frames, f["at"]+601)
    assert len(picks) == 2
    with closing(sh.ledger(tmp_path)) as db:
        forecast = sh.predict(frames, slot, {})
        for row in forecast["rows"]:
            row.update(reason="matched", probability=.75)
        db.execute("INSERT INTO forecasts VALUES(?,?,?)", (slot, f["at"]+3, sh.dump(forecast)))
        report = sh.evaluate(db, frames, picks)
    assert report["calibration"]["brier"] == .3125
    assert report["calibration"]["n"] == 2
    assert {r["lane"]:r["delta"] for r in report["comparisons"]} == {
        "prospective":5, "replay":None, "shadow vs Qwen":-5}


def test_sessions_restart_and_expiry(tmp_path, monkeypatch):
    samples(tmp_path)
    close = AT.replace(hour=22)
    sh.tick(tmp_path, close)
    sh.tick(tmp_path, close+timedelta(minutes=1))
    view = sh.status(tmp_path, close.timestamp())
    assert view["phase"] == "close" and view["created"] == close.timestamp()
    assert view["target"] == "2026-12-15"
    assert "PRIVATE" not in str(view)
    pre = AT.replace(day=15, hour=14)
    sh.tick(tmp_path, pre)
    frames = samples(tmp_path, AT+timedelta(days=1))
    now = AT+timedelta(days=1, minutes=15)
    monkeypatch.setattr(sh.time, "time", lambda:now.timestamp()+1)
    sh.tick(tmp_path, now)
    sh.tick(tmp_path, now)
    view = sh.status(tmp_path, now.timestamp()+2)
    assert view["phase"] == "preopen" and view["samples"] == 6
    assert view["forecast"]["rows"][0]["reason"] == "incomplete prior session"
    assert sh.status(tmp_path, now.timestamp()+300)["forecast"] is None
    assert sh.status(tmp_path, view["expires"])["expired"]
    with closing(sh.ledger(tmp_path)) as db:
        assert db.execute("SELECT count(*) FROM forecasts").fetchone()[0] == 1
    assert (tmp_path/"shadow-v1.sqlite").stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("now,target", [
    ("2026-11-27T18:10:00+00:00","2026-11-30"),
    ("2026-12-25T15:00:00+00:00","2026-12-28"),
    ("2026-03-09T13:00:00+00:00","2026-03-09")])
def test_calendar(tmp_path, now, target):
    sqlite3.connect(tmp_path/"samples.sqlite").execute("CREATE TABLE samples(slot INTEGER,payload BLOB)").connection.close()
    t = datetime.fromisoformat(now)
    sh.tick(tmp_path, t)
    assert sh.status(tmp_path, t.timestamp())["target"] == target


def test_owner(public, monkeypatch, tmp_path):
    path = "/dashboard/ai-research?shadow_only=true"
    monkeypatch.setattr(ai.research, "root", tmp_path)
    assert public.get(path).status_code == 401
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda:{"iss":"test","sub":"owner"})
    monkeypatch.setattr(ticket_broker, "authorized", lambda x:False)
    assert public.get(path).status_code == 403
    monkeypatch.setattr(ticket_broker, "authorized", lambda x:True)
    result = public.get(path)
    assert result.json() == {"shadow":None} and "no-store" in result.headers["cache-control"]


def test_failure_retries_without_qwen(tmp_path, monkeypatch):
    worker = ai.Research(tmp_path)
    (tmp_path/"enabled").touch()
    monkeypatch.setattr(ai, "RESERVE", 0)
    monkeypatch.delenv("DASHBOARD_QWEN_HOST", raising=False)
    def fail(*args):
        raise sqlite3.OperationalError()
    monkeypatch.setattr(sh, "tick", fail)
    asyncio.run(worker.step())
    assert worker.shadow_error and not worker.shadow_view()
    worker.next_shadow = 0
    monkeypatch.setattr(sh, "tick", lambda *_:None)
    asyncio.run(worker.step())
    assert not worker.shadow_error


def test_frozen_challenger_and_next_session(tmp_path, monkeypatch):
    # Create twenty complete training sessions in the compact ledger.
    frames = samples(tmp_path, AT+timedelta(days=1))
    template = frames[min(frames)]
    day = AT.date()
    with closing(sh.ledger(tmp_path)) as db, db:
        count = 0
        while count < 20:
            session = sh.get_market_session(sh.MarketCalendar.NYSE, day)
            if session:
                t = session.market_open+timedelta(seconds=16)
                while t < session.market_close:
                    phase = ("open" if t-session.market_open < timedelta(hours=1)
                             else "close" if session.market_close-t <= timedelta(hours=1) else "mid")
                    body = dict(template, day=str(day), at=t.timestamp(), phase=phase)
                    db.execute("INSERT INTO frames VALUES(?,?,?)",
                               (int(t.timestamp())//300, str(day), sh.dump(body)))
                    t += timedelta(minutes=5)
                count += 1
            day -= timedelta(days=1)
    today = AT+timedelta(days=1)
    sh.tick(tmp_path, today.replace(hour=14))
    now = today+timedelta(minutes=15)
    monkeypatch.setattr(sh.time, "time", lambda:now.timestamp()+1)
    sh.tick(tmp_path, now)
    result = sh.status(tmp_path, now.timestamp()+5)
    assert result["usable"] and result["sessions"] == 20
    assert [r["shadow"] for r in result["forecast"]["rows"]] == [2, 1]
    assert result["performance"]["calibration"]["n"] == 0
    end = today.replace(hour=22)
    sh.tick(tmp_path, end)
    report = sh.status(tmp_path, end.timestamp())["performance"]
    assert report["delta"] == 5 and report["calibration"]["n"] == 2
    assert report["calibration"]["brier"] < .25


def test_no_retroactive_forecast(tmp_path, monkeypatch):
    samples(tmp_path)
    monkeypatch.setattr(sh.time, "time", lambda:AT.timestamp()+301)
    sh.tick(tmp_path, AT)
    with closing(sh.ledger(tmp_path)) as db:
        assert db.execute("SELECT count(*) FROM forecasts").fetchone()[0] == 0
        assert db.execute("SELECT id FROM summaries").fetchone()[0].endswith("/recovery")
