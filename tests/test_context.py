from datetime import timedelta

import pytest

from app.analytics.context import Event, VolatilitySample, market_context
from app.data.market import HistoricalPriceBar
from app.market_calendar import MarketCalendar, get_market_session
from app.services.history import capture_chain, publish_context
from tests.test_account_research import OWNER
from tests.test_discovery_intraday import intraday_chain
from tests.test_single_discovery import AT


def bars():
    records = []
    day = AT.date()
    while len(records) < 24:
        day -= timedelta(days=1)
        session = get_market_session(MarketCalendar.NYSE, day)
        if session:
            price = 100 - len(records)
            records.append(HistoricalPriceBar(
                timestamp=session.market_close, open=price, high=price,
                low=price, close=price, volume=1000,
            ))
    return records[::-1]


def test_aligned_market_evidence(db_session):
    daily = bars()
    event = Event(kind="earnings", symbol="SPY", name="Synthetic event",
                  announced_at=AT, occurs_at=AT+timedelta(days=1))
    samples = [VolatilitySample(symbol="SPY", observed_at=b.timestamp,
                                calendar_dte=0, atm_iv=.15+i/100)
               for i,b in enumerate(daily)]
    capture_chain(db_session, OWNER, intraday_chain(AT), available_at=AT)
    row = publish_context(db_session, OWNER, "SPY", at=AT, bars=daily, benchmark=daily,
                          iv_history=samples, events=[
                              event, event.model_copy(update={"announced_at": AT+timedelta(minutes=5)}),
                              event.model_copy(update={"symbol": "QQQ"}),
                          ])
    value = row.payload
    assert value["benchmark_correlation"] == pytest.approx(1)
    assert value["regime"] == "uptrend"
    assert value["sma20"] == 90.5
    assert value["iv_rank"] == pytest.approx(10/23)
    assert value["iv_percentile"] == pytest.approx(11/24)
    assert value["terms"][0]["put_minus_call_skew"] == 0
    assert len(value["events"]) == 1


def test_unknown_calendar_and_iv_are_not_empty_or_zero():
    result = market_context(intraday_chain(AT), bars(), at=AT)
    assert result.events is None
    assert result.iv_rank is result.iv_percentile is None
    assert result.benchmark_correlation is None


@pytest.mark.parametrize("issue", ["duplicate", "gap", "future", "stale"])
def test_invalid_daily_coverage(issue):
    daily = bars()
    if issue == "duplicate":
        daily[2] = daily[1]
    if issue == "gap":
        daily.pop(2)
    if issue == "future":
        daily[-1] = daily[-1].model_copy(update={"timestamp": AT+timedelta(hours=6)})
    if issue == "stale":
        daily.pop()
    with pytest.raises(ValueError):
        market_context(intraday_chain(AT), daily, at=AT)
