from contextlib import closing
from datetime import date,timedelta
import json

from app.services import ai_research,closing_reports as c


def test_archive(tmp_path):
    session=c.get_market_session(c.MarketCalendar.NYSE,date(2026,12,23))
    early=c.get_market_session(c.MarketCalendar.NYSE,date(2026,12,24))
    assert not c.report(tmp_path)['days']
    start=int(session.market_open.timestamp())//300
    with closing(ai_research.ledger(tmp_path)) as db,db:
        for i,(pick,net,base) in enumerate([(2,4,2),(1,-2,-2),(0,None,None),(2,4,None),(2,4,1)]):
            slot=start+i
            body=dict(model='qwen/qwen3-14b',pick=pick,rows=[dict(rank=j,strategy='spread') for j in (1,2)])
            db.execute('INSERT INTO reports VALUES(?,?,?,?,?,?,?,?)',
                       (str(i),'review',slot,slot*300+30,json.dumps(body),net,base,slot*300+(601 if i==4 else 301)))
    assert c.step(tmp_path,session.market_close+timedelta(minutes=44))==60
    assert c.step(tmp_path,session.market_close+timedelta(minutes=45))==2
    before=c.report(tmp_path)
    q=before['selected']['recommendations']
    assert q['reviews']==5 and q['abstained']==1 and q['unmatched']==2
    assert q['groups']['all']==dict(n=2,positive=1,changed=1,better=1,worse=0,qwen=2,first=0)
    with closing(ai_research.ledger(tmp_path)) as db,db:
        db.execute('UPDATE reports SET outcome=99')
    assert c.step(tmp_path,early.market_close+timedelta(minutes=45))==2
    assert c.step(tmp_path,early.market_close+timedelta(days=1))==60
    assert c.report(tmp_path)['days']==['2026-12-24','2026-12-23']
    assert c.report(tmp_path)['trend'][-1]['score'] is None
    assert c.report(tmp_path,'2026-12-23')['trend']==before['trend']
    assert c.report(tmp_path,'2026-12-25')['selected'] is None


def test_execution():
    stats=c.execution([dict(closed=None),dict(closed=1,legs=[1,2],fees=4,net=-1,
        execution=dict(entry_delay=.5,exit_delay=None,entry_source='stream'))])
    assert stats['entry']==[1,500,500,500] and stats['exit'] is None
    assert stats['slippage']==1.4 and stats['gross']==3 and stats['erased']==1
