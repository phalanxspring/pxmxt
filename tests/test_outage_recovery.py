from contextlib import closing
from datetime import datetime,timedelta,timezone
from unittest.mock import Mock
import pytest

from app.services import outage_recovery as r
from app.data.providers.schwab import SchwabMarketDataProvider
from tests.test_historical_qqq import series
from tests.test_schwab_provider import FakeResponse,FakeSchwabClient

NOW=datetime(2026,12,23,15,8,tzinfo=timezone.utc)


def test_bounded_provider():
    c=FakeSchwabClient()
    c.get_price_history_every_five_minutes=Mock(return_value=FakeResponse(
        dict(symbol="QQQ",candles=[],empty=True)))
    p=SchwabMarketDataProvider(c)
    with pytest.raises(ValueError):
        p.outage_history("XYZ")
    assert p.outage_history("QQQ")==[]
    args=c.get_price_history_every_five_minutes.call_args.kwargs
    assert args["need_extended_hours_data"] is True
    assert args["start_datetime"].date()==r.FIRST
    assert args["end_datetime"].date()==r.LAST


def test_recovery(tmp_path,monkeypatch):
    monkeypatch.setattr(r.snapshots,"BASKET",("QQQ",))
    session=r.history.days(r.FIRST)[r.FIRST]
    bars=series(session)
    before=bars[0].model_copy(update={"timestamp":session.market_open-timedelta(minutes=5)})
    after=bars[-1].model_copy(update={"timestamp":session.market_close})
    fetch=Mock(return_value=[before,*bars,after])
    daily=Mock(return_value=[bars[-1]])
    with closing(r.snapshots.ledger(tmp_path)) as src,src:
        for b in [before,*bars,after]:
            src.execute("INSERT INTO quotes VALUES(?,?,?,0,'SchwabAuthError',0,0,0,'{}')",
                        r.snapshots.window(b.timestamp))
    assert r.step(tmp_path,NOW,fetch,daily)==45
    fetch.assert_not_called()
    with closing(r.snapshots.ledger(tmp_path)) as src,src:
        for i in (0,1):
            src.execute("INSERT INTO quotes VALUES(?,?,?,?,'received',?,1,0,'{}')",
                        (*r.snapshots.window(NOW),i,NOW.timestamp()))
    assert r.step(tmp_path,NOW,fetch,daily)==3
    assert r.step(tmp_path,NOW,fetch,daily)==3600
    fetch.assert_called_once()
    with closing(r.ledger(tmp_path)) as db:
        assert db.execute("SELECT count(*) FROM bars").fetchone()==(80,)
    with closing(r.history.ledger(tmp_path)) as db:
        assert db.execute("SELECT symbol,day FROM sessions").fetchone()==("QQQ",str(r.FIRST))
    assert len(r.missing(tmp_path,NOW.timestamp()))==80


def test_no_false_history(tmp_path):
    session=r.history.days(r.FIRST)[r.FIRST]
    bars=series(session)
    with closing(r.ledger(tmp_path)) as db:
        assert r.save(tmp_path,db,"QQQ",bars,{int(bars[0].timestamp.timestamp())},
                      NOW.timestamp(),lambda *_:[])==1
        assert r.save(tmp_path,db,"MSFT",bars,{int(b.timestamp.timestamp()) for b in bars},
                      NOW.timestamp(),None)==78
    assert not (tmp_path/r.history.FILE).exists()
    assert not (tmp_path/r.economy.FILE).exists()
