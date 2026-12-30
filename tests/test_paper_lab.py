from collections import Counter
from contextlib import closing
from datetime import timedelta
import json

import pytest

from app.services import paper_archive, paper_lab, scan_evidence
from review import package_fills as fills, paper_lab as research
from test_session_paper import A, B, DAY, END, SESSION, T, books, candidate, p, quotes, screen


def snap(t, n=2):
    return t, {A:[t,1.29,1.30,n,8], B:[t,1,1.01,8,n]}, {}


def test_atomic_size_and_competition():
    legs = candidate()["legs"]
    used = Counter()
    def take(t,n):
        return fills.consume(legs,snap(t,n),True,T,T+10,5,used,1)
    assert take(T+1,2) == (1,24.7)
    assert take(T+2,2) == (0,0)
    assert take(T+3,4)[0] == 2
    assert take(T+4,1)[0] == 0
    assert fills.consume(legs,snap(T+1),False,T,T+2,5,used,0)[0] == 5


@pytest.mark.parametrize("error", ["skew","missing","stale","future","fractional","locked","late"])
def test_unusable(error):
    t = T+2
    batch = snap(t)
    if error=="skew":
        batch[1][A][0] -= .3
    if error=="missing":
        batch[2][B] = "missing"
    if error=="stale":
        batch[1][A][0] -= 1
    if error=="future":
        batch[1][B][0] += .1
    if error=="fractional":
        batch[1][B][-1] = 1.5
    if error=="locked":
        batch[1][A][2] = 1.29
    used = Counter()
    assert fills.consume(candidate()["legs"],batch,True,T,t if error=="late" else t+1,3,used,0)==(0,0)
    assert not used


def test_unpriced_exit_and_shared_size():
    x = dict(candidate(),entry_delay=2,trigger=T+4)
    r = dict(entered=T+2,closed=T+6,x=x,net=10)
    result = fills.replay([r,r],lambda t:snap(t) if t==T+1 else None,3,0,END)
    assert result["opened"]==result["unpriced"]==2
    assert result["partial"]==result["no_entry"]==1
    assert result["net"] is result["control"] is None


def seed(root):
    slot = int(T//300)
    (root/"enabled").touch()
    args = 600,T,books()
    best = screen("QQQ",SESSION,T,*args)
    answers = {"bear_call":"include"}
    with closing(p.ledger(root)) as db:
        db.execute("INSERT INTO scans VALUES(?,?,?,'started',NULL)",(str(DAY),"QQQ",slot))
        p.finish(db,str(DAY),"QQQ",slot,best,answers,T,END)
    scan_evidence.capture(root,"QQQ",slot,T,args,best,answers)
    for dt,ask in [(1,1.30),(2,1.1),(3,1.1)]:
        p.event(root,quotes(T+dt,ask),T+dt,"stream")
    return root/scan_evidence.FOLDER/f"{slot}-QQQ.json"


def test_postclose(tmp_path,monkeypatch):
    monkeypatch.setattr(scan_evidence,"RESERVE",0)
    monkeypatch.setattr(paper_archive,"RESERVE",0)
    path = seed(tmp_path)
    assert path.stat().st_mode & 0o077 == 0
    with pytest.raises(ValueError):
        research.report(tmp_path,DAY,SESSION.market_close)
    raw = []
    for dt in (1,3):
        at,book,missing = snap(T+dt)
        raw.append((int(at),at,json.dumps(book),json.dumps(missing)))
    paper_archive.write(tmp_path,raw,T+4)
    def run():
        return research.report(tmp_path,DAY,SESSION.market_close+timedelta(minutes=2))
    data = run()
    q = data.screens["QQQ"]
    assert q.reproduced==1 and q.decisions["bear_call"]["entered"]==1
    assert q.decisions["short_call"]["unbounded short call"]==2
    arm = data.portfolios["operational"]
    assert len(arm.cases)==1 and arm.cases[0].realized==11.4
    assert arm.fills[2].opened==2 and arm.fills[2].partial==1
    assert arm.fills[2].control==22.8
    assert A not in data.model_dump_json()
    raw = json.loads(path.read_text())
    raw["picks"] = {}
    path.write_text(json.dumps(raw))
    assert run().screens["QQQ"].mismatched==1
    path.unlink()
    assert run().screens["QQQ"].missing==1


def test_capture_reserve_and_retention(tmp_path,monkeypatch):
    monkeypatch.setattr(scan_evidence,"RESERVE",0)
    path = seed(tmp_path)
    old = tmp_path/scan_evidence.FOLDER/"1-QQQ.json"
    old.touch()
    monkeypatch.setattr(scan_evidence,"RESERVE",10**25)
    scan_evidence.capture(tmp_path,"NDX",int(T//300),T,(600,T,books()),{}, {})
    assert path.exists() and not old.exists()
    assert len(list(path.parent.iterdir()))==1


def test_managed_states_and_publication(tmp_path,monkeypatch):
    from test_session_paper import study_start
    monkeypatch.setattr(scan_evidence,"RESERVE",0)
    study_start(tmp_path)
    seed(tmp_path)
    for dt,ask in [(1,1.3),(2,1.1),(3,1.1)]:
        p.event(tmp_path,quotes(T+dt,ask),T+dt,"stream")
    monkeypatch.setattr(paper_lab,"FOLDER",tmp_path/"output")
    research.publish(tmp_path,DAY)
    data = paper_lab.load(DAY)["report"]
    assert set(data["portfolios"])==set(paper_lab.ARMS)
    assert not data["archive"]
    assert data["portfolios"]["control"]["decisions"]["bear_call"]=={"skip":1}
    for arm in ("primary","challenger"):
        assert data["portfolios"][arm]["decisions"]["bear_call"]=={"entered":1}
        assert len(data["portfolios"][arm]["cases"])==1
        assert data["portfolios"][arm]["fills"]==[]
    assert (paper_lab.FOLDER/f"{DAY}.json").stat().st_mode & 0o077 == 0


def test_actual_scan_records_skip(tmp_path,monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock
    monkeypatch.setattr(scan_evidence,"RESERVE",0)
    monkeypatch.setattr(p,"time",type("Clock",(),{"time":lambda:T+80}))
    monkeypatch.setattr(p,"snapshot",lambda *_:(600,T+80,books(T+80)))
    monkeypatch.setattr(p.ai,"ask",AsyncMock(return_value={"bear_call":"skip"}))
    asyncio.run(p.scan(tmp_path,"QQQ",SESSION,int(T//300)))
    with closing(p.ledger(tmp_path)) as db:
        f = research.funnel(tmp_path,SESSION,"QQQ",db)
        assert f["decisions"]["bear_call"]["Qwen skipped"]==1
        assert not db.execute("SELECT 1 FROM signals").fetchall()
