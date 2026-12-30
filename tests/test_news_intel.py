import asyncio
from contextlib import closing
from datetime import datetime, timezone
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.api.auth import get_current_user
from app.main import app
from app.services import news_intel as n, news_sources as feeds, qqq_research, ticket_broker, strike_desk
from tests.test_hosted import public

AT = datetime(2026,12,16,15,tzinfo=timezone.utc)
T = AT.timestamp()
R = dict(direction="bullish",severity="high",relevance="high",topic="earnings")


def test_feeds():
    raw = json.dumps(dict(articles=[
        dict(seendate="20261216T145500Z",title="Chip news"),
        dict(seendate="20261216T150100Z",title="Future")])).encode()
    assert [x["title"] for x in feeds.parse("GDELT",raw,AT)]==["Chip news"]
    filing = dict(cik="0001045810",filings=dict(recent=dict(form=["8-K","4"],
        acceptanceDateTime=["2026-12-16T14:59:00Z"]*2,items=["2.02",""],accessionNumber=["123","456"])))
    assert len(feeds.parse("SEC NVDA",json.dumps(filing),AT))==1
    with pytest.raises(ValueError):
        feeds.parse("SEC AMD",json.dumps(filing),AT)
    calendar = b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART;VALUE=DATE-TIME:20261216T151000Z\nSUMMARY:PCE\nEND:VEVENT"
    assert feeds.parse("BEA calendar",calendar,AT)[0]["at"]==T+600
    with pytest.raises(ValueError):
        feeds.parse("BEA",b"<!DOCTYPE x>",AT)


def test_weights():
    source = dict(cusip="QQQ",effectiveDate="2026-12-15",
        holdings=[dict(ticker=s,percentageOfTotalNetAssets=3) for s in [*feeds.ISSUERS,"GOOG"]])
    assert feeds.weights(json.dumps(source),AT)["values"]["GOOGL"]==6
    source["effectiveDate"]="2026-12-17"
    with pytest.raises(ValueError):
        feeds.weights(json.dumps(source),AT)


def story(root,title,when=T):
    n.collect_one(root,"Yahoo QQQ","available",[dict(title=title,at=when-10)],when)
    return n.pending(root,when)


def test_archive_conflict_and_backfill(tmp_path):
    item = story(tmp_path,"Nvidia issues new guidance")
    story(tmp_path,"NVIDIA issues new guidance.")
    assert n.report(tmp_path,T)["pending"]==1
    n.finish(tmp_path,item,R,T+5)
    assert n.brief(tmp_path,T)["bias"] is None
    assert n.brief(tmp_path,T+6)["breaking"]==1
    assert n.brief(tmp_path,T+900)["bias"]<n.brief(tmp_path,T+6)["bias"]
    second = story(tmp_path,"Oil demand slows",T+10)
    n.finish(tmp_path,second,dict(R,direction="bearish"),T+11)
    assert n.brief(tmp_path,T+20)["conflict"]
    assert n.brief(tmp_path,T+3700)["bias"] is None
    third = story(tmp_path,"Q3 numbers",T+4000)
    n.finish(tmp_path,third,None,T+4000)
    assert n.pending(tmp_path,T+4200) is None
    assert n.pending(tmp_path,T+4300)==third
    n.finish(tmp_path,third,R,T+4401)
    d = n.report(tmp_path,T+4402)
    assert d["replay"]==1 and d["pending"]==0 and d["summary"]["bias"] is None


def test_calendar_and_risk(tmp_path):
    n.collect_one(tmp_path,"BEA calendar","available",[dict(at=T+100,title="PCE")],T)
    s = n.brief(tmp_path,T)
    assert s["window"] and not n.brief(tmp_path,T+701)["window"]
    candidate = SimpleNamespace(strategy="bear_call")
    assert n.advice(s,candidate,None)
    s.update(window=False,bias=.5,breaking=1,directional_alert=True,confirmation=dict(agrees=True,rising=True))
    assert n.advice(s,candidate,[2,.1]) and not n.advice(s,candidate,[2,-.1])
    assert not n.advice(s,SimpleNamespace(strategy="bull_put"),[2,.1])
    assert "PCE" not in str(n.prompt(s))


def test_score_and_volume(tmp_path):
    item = story(tmp_path,"Macro")
    n.finish(tmp_path,item,R,T)
    start = int(T//300)
    frames = {start+i:dict(day="2026-12-16",at=T+300*i,observed=T+300*i,
              spot=100+i,volume=100*i*i) for i in range(4)}
    with closing(strike_desk.ledger(tmp_path)) as db,db:
        for slot,x in frames.items():
            db.execute("INSERT INTO captures VALUES(?,?,?)",(slot,x["day"],json.dumps(x)))
    assert n.brief(tmp_path,T+600)["confirmation"]["rising"]
    n.score(tmp_path,T+1000)
    d = n.report(tmp_path,T+1000)
    assert d["hits"]==d["n"]==1 and not d["eligible"]
    assert d["rows"][0]["move"]["volume"]==900
    del frames[start+1]
    assert n.reaction(frames,T,T+1000) is None


def test_offline_queue(tmp_path,monkeypatch):
    story(tmp_path,"Archived headline")
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","127.0.0.1")
    ask = AsyncMock(side_effect=TimeoutError)
    monkeypatch.setattr(n.ai,"ask",ask)
    assert asyncio.run(n.review_one(tmp_path))==60
    assert n.report(tmp_path,T)["pending"]==1


def test_news_permissions(public,monkeypatch,tmp_path):
    path="/dashboard/news-intelligence"
    monkeypatch.setattr(qqq_research.collector,"root",tmp_path)
    assert public.get(path).status_code==401
    monkeypatch.setitem(app.dependency_overrides,get_current_user,lambda:{"iss":"test","sub":"owner"})
    monkeypatch.setattr(ticket_broker,"authorized",lambda _:False)
    assert public.get(path).status_code==403
    monkeypatch.setattr(ticket_broker,"authorized",lambda _:True)
    response=public.get(path)
    assert response.json()==dict(report=None,execution_allowed=False)
    assert "no-store" in response.headers["cache-control"]
    assert public.post(path,json={}).status_code==405


def test_gkg_file():
    import io
    import zipfile
    from app.services import gdelt_archive as g

    def pack(name):
        raw = io.BytesIO()
        with zipfile.ZipFile(raw,"w") as archive:
            rows = []
            for title in ("Nasdaq &amp; markets","Nasdaq &amp; markets","Other","Semiconductors rise"):
                fields = ["id","20261216150000","1","example.org"]+[""]*22
                rows.append("\t".join(fields+["<PAGE_TITLE>"+title+"</PAGE_TITLE>"]))
            archive.writestr(name,"\n".join(rows))
        return raw.getvalue()

    rows = g.titles(pack("20261216150000.gkg.csv"),AT)
    assert [r["title"] for r in rows]==["Nasdaq & markets","Semiconductors rise"]
    assert all(r["at"]==T for r in rows)
    with pytest.raises(ValueError):
        g.titles(pack("../20261216150000.gkg.csv"),AT)


def test_gkg_bounded(monkeypatch):
    import httpx
    from app.services import gdelt_archive as g
    urls = []
    def missing(req):
        urls.append(str(req.url))
        return httpx.Response(404)
    async def read():
        async with httpx.AsyncClient(transport=httpx.MockTransport(missing)) as client:
            return await g.recent(client,AT)
    assert asyncio.run(read())==("no recent archive",[])
    assert urls==[g.BASE+"20261216"+t+"00.gkg.csv.zip" for t in ("1500","1445","1430")]


def test_gkg_fallback_and_recovery(tmp_path,monkeypatch):
    monkeypatch.setattr(n,"due",lambda *args:["GDELT"])
    monkeypatch.setattr(n,"score",lambda *_:None)
    primary = AsyncMock(side_effect=[("ConnectTimeout",[]),("no usable entries",[])])
    monkeypatch.setattr(feeds,"fetch",primary)
    backup = AsyncMock(return_value=("available",[dict(title="Nasdaq update",at=n.time.time()-10)]))
    monkeypatch.setattr(n.gdelt_archive,"fetch",backup)
    asyncio.run(n.collect(tmp_path))
    with closing(n.ledger(tmp_path)) as db:
        assert dict(db.execute("select name,state from sources"))=={
            "GDELT":"ConnectTimeout","GDELT GKG":"available"}
        assert db.execute("select source from stories").fetchone()==("GDELT GKG",)
    asyncio.run(n.collect(tmp_path))
    backup.assert_awaited_once()
    with closing(n.ledger(tmp_path)) as db:
        assert db.execute("select state from sources where name='GDELT GKG'").fetchone()==("standby",)


def test_overnight_collection_and_premarket_replay(tmp_path,monkeypatch):
    from app.services import qwen_power as power
    monkeypatch.setattr(power,"HOME",tmp_path)
    power.save("mode",dict(mode="autodown"))
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","127.0.0.1")
    monkeypatch.setattr(power,"market",lambda dt:False)
    story(tmp_path,"Queued overnight",n.time.time()-7200)
    ask=AsyncMock(return_value=R)
    monkeypatch.setattr(n.ai,"ask",ask)
    assert power.defer_news()
    assert asyncio.run(n.review_one(tmp_path))==10
    monkeypatch.setattr(power,"market",lambda dt:True)
    assert not power.defer_news()
    for age,model in [(30,"listed"),(0,"unreachable")]:
        power.save("status",dict(at=n.time.time()-age,model=model))
        assert asyncio.run(n.review_one(tmp_path))==10
    ask.assert_not_called()
    with closing(n.ledger(tmp_path)) as db:
        assert db.execute("select attempts,reviewed from stories").fetchone()==(0,None)
    power.save("status",dict(at=n.time.time(),model="listed"))
    assert asyncio.run(n.review_one(tmp_path))==6
    assert ask.await_args.args[0]=="news_replay"
    with closing(n.ledger(tmp_path)) as db:
        assert json.loads(db.execute("select review from stories").fetchone()[0])["replay"]
