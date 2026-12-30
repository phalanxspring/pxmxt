from datetime import timedelta
import json

import pytest

from app.services import shadow_dashboard as ui
from review import publish_scorecard as pub
from test_shadow_scorecard import DAY, CLOSE, sample, report


def days(n):
    return {str(DAY-timedelta(days=i)): {"primary adaptive 1s": dict(
        n=1, original=1, alternative=5, stress=3)} for i in range(n)}


def test_roll():
    key = "primary adaptive 1s"
    timeline = days(21)
    timeline[str(DAY-timedelta(days=20))] = {}
    assert pub.aggregate(timeline)["progress"][key]["state"] == "review only"
    timeline[str(DAY-timedelta(days=7))] = {}
    p = pub.aggregate(timeline)["progress"][key]
    assert (p["matched"], p["consecutive"], p["state"]) == (19, 7, "coverage gap")
    assert p["lower"] is None


@pytest.mark.parametrize("field,value,state", [
    ("stress", 0, "stress test failed"), ("alternative", -1, "net test failed"),
    ("original", 6, "uncertain edge")])
def test_qualification(field, value, state):
    rows = days(20)
    for r in rows.values():
        r["primary adaptive 1s"][field] = value
    assert pub.aggregate(rows)["progress"]["primary adaptive 1s"]["state"] == state


def test_publisher(tmp_path, monkeypatch):
    sample(tmp_path)
    data = report(tmp_path)
    path = tmp_path/"private/dashboard.json"
    monkeypatch.setattr(ui, "FILE", path)
    monkeypatch.setattr(pub, "build", lambda *args: data)
    pub.publish(DAY, CLOSE+timedelta(minutes=2))
    assert path.stat().st_mode & 0o077 == 0
    saved = ui.load()
    assert len(saved["progress"]) == 25
    assert saved["days"][str(DAY)]["QQQ volatility"]["stress"] is None
    assert saved["days"][str(DAY)]["control execution half_target"]["alternative"] == 0
    saved["progress"]["QQQ volatility"]["state"] = "review only"
    path.write_text(json.dumps(saved))
    with pytest.raises(ValueError):
        ui.load()


def test_regular_midpoint_boundary():
    from review.shadow_scorecard import forecast
    end = CLOSE.timestamp()
    data = dict(forecasts=[dict(slot=end-2100, vol_bp=2, base_bp=1, realized_bp=3),
                           dict(slot=end-1800, vol_bp=1, base_bp=1, realized_bp=None)],
                scored=1, model_mae=1, baseline_mae=2)
    assert forecast(data, end)["n"] == 1
    data["forecasts"][1]["slot"] = end-2400
    with pytest.raises(ValueError):
        forecast(data, end)
