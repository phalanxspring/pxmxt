from datetime import datetime, timezone
from types import SimpleNamespace
import pytest

from app.api.auth import get_current_user
from app.database.repositories.research import owner_key
from app.main import app
from app.services import reported_outcomes as outcomes, position_watch
from tests.test_hosted import public

NOW = datetime(2026, 12, 15, 1, tzinfo=timezone.utc)
CLAIMS = {"iss":"test", "sub":"owner"}
OWNER = owner_key(CLAIMS)
KEY = "a"*64


def pair(expiry="2026-12-14"):
    return [dict(symbol=f"{expiry}C{strike}", root="QQQ", asset="OPTION",
                 metrics={"kind":"call"}, strike=strike, quantity=size, expiry=expiry)
            for strike, size in [(500,-1),(505,1)]]


@pytest.fixture
def queued(monkeypatch, tmp_path):
    monkeypatch.setattr(outcomes.broker, "HOME", tmp_path)
    (tmp_path/"ticket-owner").write_text(OWNER)
    outcomes.queue(OWNER, KEY, "QQQ", NOW)
    return outcomes.path_for(OWNER, KEY)


def report():
    return dict(rows=pair(), skipped=0, at=NOW.timestamp()+1)


def test_history_isolation_and_idempotence(queued, public, monkeypatch):
    data = report()
    outcomes.observe(OWNER, KEY, data)
    assert all(x["reported_expiry"] for x in data["rows"])
    outcomes.observe(OWNER, KEY, report())
    outcomes.observe(OWNER, KEY, dict(report(), rows=[]))
    assert queued.stat().st_mode & 0o777 == 0o600
    monitor = SimpleNamespace(owner=OWNER, selection={"binding":KEY})
    monkeypatch.setattr(position_watch, "monitor", monitor)
    url = "/dashboard/holdings?history=true"
    assert public.get(url).status_code == 401
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda:dict(CLAIMS, sub="other"))
    assert public.get(url).status_code == 403
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda:CLAIMS)
    result = public.get(url)
    assert "no-store" in result.headers["cache-control"]
    row, = result.json()["records"]
    assert row["source"] == "user_reported" and row["outcome"] == "expired_worthless"
    assert not {"pnl","model","account","binding"} & row.keys()
    monitor.selection["binding"] = "b"*64
    assert public.get(url).json()["records"] == []


@pytest.mark.parametrize("case", ["multiple","extra","missing","future","incomplete","late","reverse","different","wrong_size"])
def test_fail_closed(queued, case):
    d = report()
    if case == "multiple":
        d["rows"] += pair("2026-12-11")
    if case == "extra":
        d["rows"].append(pair()[0])
    if case == "missing":
        d["rows"].pop()
    if case == "future":
        d["rows"] = pair("2026-12-15")
    if case == "incomplete":
        d["skipped"] = 1
    if case == "late":
        d["at"] += 999
    if case == "reverse":
        for row in d["rows"]:
            row["quantity"] *= -1
    if case == "different":
        for row in d["rows"]:
            row["root"] = "SPY"
    if case == "wrong_size":
        d["rows"][0]["quantity"] = -2
    outcomes.observe(OWNER, KEY, d)
    outcomes.observe(OWNER, KEY, report())
    assert outcomes.read(queued)["records"] == []
    assert "pending" not in outcomes.read(queued)
