import asyncio
import json
from datetime import timedelta
from unittest.mock import AsyncMock, Mock

import pytest

from app.api.routes import live
from app.services import discovery_news, live_analysis, option_depth
from tests.test_live_discovery import (AT, ROOT, OPTIONS, api_client, desk, events, freeze,
                                       intraday_chain, app, get_current_user)


@pytest.mark.parametrize("path",["all/SPY","standalone/SPY"])
def test_context(desk,monkeypatch,path):
    at = AT + timedelta(days=2)
    freeze(monkeypatch, at)
    monkeypatch.setattr(live,"time",Mock(time=lambda:at.timestamp()))
    monkeypatch.setitem(app.dependency_overrides,get_current_user,lambda:{"exp":at.timestamp()+60})
    monkeypatch.setenv("DASHBOARD_QWEN_HOST","192.168.0.1")
    news = [dict(title="Sample event",time=AT.isoformat())]
    monkeypatch.setattr(discovery_news,"headlines",AsyncMock(return_value=news))
    model = AsyncMock(return_value=json.dumps(dict(preferred_rank=1,compare_rank=2,
                                                   focus="net_pop",emphasis="news")))
    monkeypatch.setattr(live_analysis,"_completion",model)
    subscribe = Mock()
    monkeypatch.setattr(option_depth.Depth,"sample",subscribe)
    client,provider = desk
    provider.get_option_chain.return_value = intraday_chain(AT,3)
    frame,comparison,end = events(client.get(ROOT+path,params=dict(OPTIONS,max_dte=7),
        headers={"X-Session-Preview":"include","X-Discovery-Analysis":"qwen","X-Discovery-Details":"include"}))
    assert frame["session_preview"] and comparison["analysis"]["context_used"]
    assert comparison["analysis"]["emphasis"]=="news"
    payload = json.loads(model.await_args.args[1]["messages"][1]["content"])
    assert payload["headlines"]==["Sample event"]
    assert len(payload["legs"])==len(frame["details"])==len(frame["snapshot"]["opportunities"])
    assert payload["contracts"][0][2:]==[500,2000,0.0,None,None]
    for detail in frame["details"]:
        for leg in detail["legs"]:
            assert 0 <= leg["worthless"] <= 1
            assert leg["bid_price"] <= leg["ask_price"]
            assert abs(leg["greeks"]["delta"]) <= 1
        plot = detail["plot"]
        assert plot["years"] > 0 and plot["rate"] == plot["dividend"] == 0
        assert len(plot["curves"])==3 and len(plot["curves"][0])==13
        assert plot["entry"]>plot["mark"]
        assert len({line[0] for line in plot["curves"]})==1
        payoff = sum(leg["side"]*max(0,(100-leg["strike"])*(1 if
            next(q.contract.option_type for q in provider.get_option_chain.return_value.contracts
                 if q.contract.strike==leg["strike"])=="call" else -1)) for leg in detail["legs"])
        assert plot["curves"][1][-1]==pytest.approx(payoff*100-plot["entry"])
    subscribe.assert_not_called()


def test_news_cutoff():
    xml = b'<rss><channel><item><title>Event</title><pubDate>Fri, 11 Dec 2026 15:00:00 GMT</pubDate></item></channel></rss>'
    assert discovery_news.parse(xml,AT)[0]["title"]=="Event"
    assert discovery_news.parse(xml,AT-timedelta(seconds=1))==[]
    assert discovery_news.parse(b"<!DOCTYPE rss>"+xml,AT)==[]


def test_depth_and_signed_trades(monkeypatch,tmp_path):
    depth = option_depth.Depth()
    depth.names = ("P",)
    depth.task = object()
    depth.receive({"content":[dict(key="P",BOOK_TIME=AT.timestamp()*1000,
                   BIDS=[dict(TOTAL_VOLUME=3)]*6,ASKS=[dict(TOTAL_VOLUME=2)])]})
    assert depth.sample({"P"},AT)=={"P":[15,2]}
    assert not depth.sample({"P"},AT+timedelta(seconds=16))
    file = tmp_path/"feed"
    monkeypatch.setattr(option_depth,"TRADE_FILE",file)
    assert not option_depth.signed_trades({"P"},AT)
    file.write_text(json.dumps({"P":dict(buy=7,sell=2,as_of=AT.isoformat())}))
    assert option_depth.signed_trades({"P"},AT)=={"P":[7,2]}
    assert not option_depth.signed_trades({"P"},AT+timedelta(seconds=31))


def test_read_only_options_subscription(monkeypatch):
    import schwab.streaming
    ready = asyncio.Event()
    class Stream:
        def __init__(self, client):
            self._socket = AsyncMock()
        def add_options_book_handler(self, handler):
            self.handler = handler
        async def login(self, options):
            pass
        async def options_book_subs(self, names):
            assert names==["C","P"]
            self.handler({"content":[dict(key="C",BOOK_TIME=AT.timestamp()*1000,
                BIDS=[dict(TOTAL_VOLUME=9)],ASKS=[dict(TOTAL_VOLUME=4)])]})
            ready.set()
        async def handle_message(self):
            await asyncio.sleep(10)
    monkeypatch.setattr(option_depth,"_preferences",lambda:object())
    monkeypatch.setattr(schwab.streaming,"StreamClient",Stream)
    async def check():
        depth = option_depth.Depth()
        assert not depth.sample({"P","C"},AT)
        await asyncio.wait_for(ready.wait(),2)
        assert depth.sample({"P","C"},AT)=={"C":[9,4]}
        await depth.close()
        assert not depth.books
    asyncio.run(check())


@pytest.mark.parametrize("kind", ["call", "put"])
def test_ticket_worthless_probability(kind):
    from types import SimpleNamespace
    from app.services.discovery_context import _worthless
    from app.expiration_time import resolve_expiration_timing
    from math import erf, sqrt
    chain = intraday_chain(AT, 3)
    quote = next(q for q in chain.contracts if q.contract.option_type == kind)
    result = SimpleNamespace(underlying_price=quote.contract.strike, evaluated_at=AT)
    params = SimpleNamespace(risk_free_rate=0, dividend_yield=0)
    years = resolve_expiration_timing(quote.contract, evaluated_at=AT).time_to_expiry
    z = quote.implied_volatility * sqrt(years) / 2
    expected = .5*(1+erf(z/sqrt(2)))
    assert _worthless(quote, result, params) == pytest.approx(expected if kind == "call" else 1-expected)
    assert _worthless(quote.model_copy(update={"implied_volatility": None}), result, params) is None
