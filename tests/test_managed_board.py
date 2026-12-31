from datetime import datetime
import json
from zoneinfo import ZoneInfo

import pytest

from app.services import managed_board as ui, shadow_dashboard, shadow_board
from review import managed_edge as worker

NOW = datetime(2026,12,31,17,tzinfo=ZoneInfo("America/New_York"))
DAY = str(worker.FIRST)


def report():
    ledgers={}
    for i,a in enumerate(worker.ARMS,1):
        ledgers[a]=dict(gaps={},decisions={"secret":"hidden"},
                        matched={k:dict(worker.metrics([(-i,0),(4,0)]),rejected=2) for k in worker.MODELS},
                        prospective={k:worker.metrics([(-i,0)]) for k in worker.MODELS})
    doc=dict(day=DAY,at=NOW.timestamp(),mode="shadow",promotion=False,version=1,closed=True,
             invalid=dict.fromkeys(worker.ARMS,0),portfolios=ledgers)
    doc["validation"]=worker.validate([doc])
    return doc


def test_real_contract(tmp_path,monkeypatch):
    assert set(ui.MODELS)==set(worker.MODELS)
    monkeypatch.setattr(shadow_board,"ROOT",tmp_path)
    path=tmp_path/f"managed-edge-{DAY}.json"
    path.write_text(json.dumps(report()))
    for i,a in enumerate(shadow_dashboard.ARMS,1):
        payload=shadow_board.load(a,5,NOW)["managed"]
        assert "hidden" not in json.dumps(payload)
        assert payload["available"]==1
        for r in payload["rows"]:
            assert r["eligible"]==1 and r["remaining"]==79 and r["status"]=="Collecting"
            assert r["matched"]["delta"]==i-4 and r["forward"]["delta"]==i
            assert r["matched"]["rejected"]==(None if r["key"]=="stopping" else 2)
    assert shadow_board.load("primary",5,NOW.replace(hour=12))["managed"]["sessions"]==0


@pytest.mark.parametrize("bad",["future","missing","open","wrong_day","invalid","wrong_net","unsettled"])
def test_gaps(tmp_path,monkeypatch,bad):
    monkeypatch.setattr(shadow_board,"ROOT",tmp_path)
    doc=report()
    if bad=="future":
        doc["at"]+=100
    if bad=="open":
        doc["closed"]=False
    if bad=="wrong_day":
        doc["day"]="2026-12-29"
    if bad=="invalid":
        doc["invalid"]["control"]=1
    if bad=="unsettled":
        doc["portfolios"]["control"]["gaps"]["unsettled"]=1
    if bad=="wrong_net":
        doc["portfolios"]["control"]["prospective"]["managed"]["delta"]=100
    if bad!="missing":
        (tmp_path/f"managed-edge-{DAY}.json").write_text(json.dumps(doc))
    row=shadow_board.load("control",20,NOW)["managed"]["rows"][0]
    assert row["status"]=="Evidence gap" and row["forward"]["delta"] is None


def test_stages_and_period():
    def sample(i):
        return str(i),dict(test=dict(forward=dict(delta=2,alternative=3,baseline=1,n=4),
                                     validation=(i,0,2*i,True,.04)))
    days=[sample(i) for i in range(1,81)]
    assert ui.progress(days,"test")["status"]=="Review only"
    assert ui.totals(days[-5:],"test","forward")["delta"]==10
    assert ui.progress(days,"test")["validation_delta"]==160
    days[-1][1]["test"]["validation"]=(80,0,170,True,.04)
    assert ui.progress(days,"test")["status"]=="Verify totals"
    days[-1][1]["test"]["validation"]=(80,0,160,False,.2)
    assert ui.progress(days,"test")["status"]=="Test failed"
    empty=[("x",dict(test=dict(forward=None,validation=(0,0,None,False,None))))]*81
    assert ui.progress(empty,"test")["status"]=="Insufficient sessions"
