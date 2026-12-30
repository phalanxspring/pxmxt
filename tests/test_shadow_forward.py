from datetime import timedelta

import pytest

from app.services import shadow_dashboard as ui
from review import shadow_forward as f


def fixture():
    sample = dict(n=1, original=1, alternative=2, stress=.5)
    return dict(days={day: {k:dict(sample) for k in ui.KEYS} for day, _ in f.calendar()})


def test_predeclared_blocks_and_no_early_results():
    calendar = f.calendar()
    assert len(calendar) == 80
    assert calendar[0][0] == "2026-12-30"
    assert all(d != "2027-01-01" for d, _ in calendar)
    card = fixture()
    at = calendar[29][1]
    result = f.study(card, at)
    assert result["stages"]["test"]["sessions_remaining"] == 50
    card["days"][calendar[40][0]] = {}
    assert f.study(card, at) == result
    assert not f.study(card, calendar[-1][1]-timedelta(seconds=1))["complete"]
    with pytest.raises(ValueError):
        f.study(card, at.replace(tzinfo=None))


def test_zero_ties_and_full_family():
    assert f.sign_flip([0]*50) == 1
    assert f.sign_flip([1]*50) == 1/1024
    assert f.sign_flip([-1]*50) == 1
    with pytest.raises(ValueError):
        f.sign_flip([1]*49)
    with pytest.raises(ValueError):
        f.holm({"single": .001})
    raw = dict.fromkeys(ui.KEYS, 1)
    raw[ui.KEYS[0]], raw[ui.KEYS[1]] = .001, .00101
    adj = f.holm(raw)
    assert adj[ui.KEYS[0]] == adj[ui.KEYS[1]] == .025


def test_missing_dates_never_replaced_and_costs_matter():
    card = fixture()
    calendar = f.calendar()
    day = calendar[30][0]
    del card["days"][day][ui.KEYS[1]]
    card["days"][day][ui.KEYS[2]]["stress"] = -100
    card["days"][calendar[20][0]][ui.KEYS[3]]["alternative"] = -100
    result = f.study(card, calendar[-1][1])
    assert result["complete"]
    v, missing, cost, replica, good = [result["series"][k] for k in ui.KEYS[:5]]
    assert v["test"]["change"] == -1 and v["test"]["alternative_net"] is None
    assert missing["adjusted_p"] == 1 and missing["test"]["missing"] == 1
    assert not any(s["review_only"] for s in (v, missing, cost, replica))
    assert good["review_only"] and good["test"]["change"] == 50
    assert good["test"]["alternative_net"] == 100
    assert good["test"]["stressed_change"] == 25
