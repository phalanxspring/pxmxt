from datetime import timedelta

import pytest

from app.analytics.replay import Costs, Forecast, replay, summarize, walk_forward
from app.services.history import backtest, capture_chain, chain_at
from tests.test_account_research import OWNER
from tests.test_discovery_intraday import intraday_chain
from tests.test_single_discovery import AT

COST = Costs(fee_per_contract_per_side=.65, slippage_per_share_per_side=.01)
END = AT + timedelta(minutes=30)
TRADE = Forecast(strategy="long_call", long_symbol="C100", quantity=1,
                 entry=AT, exit=END, pop=.6, expected_net_pnl=5, regime="normal")


def test_archive_and_execution_costs(db_session):
    capture_chain(db_session, OWNER, intraday_chain(AT), available_at=AT+timedelta(seconds=1))
    assert chain_at(db_session, OWNER, "SPY", AT) is None
    assert chain_at(db_session, "a"*64, "SPY", END) is None
    capture_chain(db_session, OWNER, intraday_chain(END), available_at=END)
    trade = TRADE.model_copy(update={"entry": AT+timedelta(seconds=1)})
    row = backtest(db_session, OWNER, "SPY", "test", [trade], COST,
                   first_test=AT, window=timedelta(hours=1), folds=1, as_of=AT+timedelta(hours=1))
    summary = row.payload["overall"]
    assert summary["realized_net"] == pytest.approx(-13.3)
    assert summary["brier"] == pytest.approx(.36)
    assert summary["mean_ev_error"] == pytest.approx(-18.3)
    assert summary["closed_trade_drawdown"] == pytest.approx(13.3)


def test_unavailable_outcome_and_future_data(db_session):
    chain = intraday_chain(END)
    with pytest.raises(ValueError, match="chronology"):
        capture_chain(db_session, OWNER, chain, available_at=AT)
    with pytest.raises(ValueError, match="Future"):
        replay(TRADE, chain, chain, COST)
    stats = summarize([replay(TRADE, None, chain, COST)])
    assert stats == dict(trials=1, completed=0, exclusions={"missing_chain": 1})


def test_time_split_purges_overlapping_outcomes():
    outcome = replay(TRADE, intraday_chain(AT), intraday_chain(END), COST)
    first, second = walk_forward([outcome], first_test=AT, window=timedelta(minutes=30), folds=2)
    assert first["censored"] == 1
    assert not second["train"]["trials"]
    last, = walk_forward([outcome], first_test=END+timedelta(seconds=1),
                         window=timedelta(hours=1), folds=1)
    assert last["train"]["completed"] == 1


def test_liquidity_and_short_assignment_screen():
    entry, exit = intraday_chain(AT), intraday_chain(END)
    too_large = TRADE.model_copy(update={"quantity": 21})
    assert replay(too_large, entry, exit, COST).excluded == "illiquid"
    short = Forecast(strategy="short_put", short_symbol="P95", quantity=1, entry=AT,
                     exit=END, pop=.6, expected_net_pnl=5, regime="test")
    assert replay(short, entry, exit, COST).pnl == pytest.approx(-13.3)


def test_stale_exits_count_as_unavailable():
    chain = intraday_chain(AT)
    outcome = replay(TRADE, chain, chain, COST)
    assert outcome.excluded == "invalid_chain"
    assert outcome.pnl is None


def test_short_itm_exit_is_excluded():
    from tests.support.market_quality import valid_underlying_observations
    closing = intraday_chain(END).model_copy(update={
        "underlying_price": 101,
        "underlying_observations": valid_underlying_observations("SPY", 101.0, END),
    })
    short = Forecast(strategy="short_call", short_symbol="C100", quantity=1,
                     entry=AT, exit=END, pop=.4, expected_net_pnl=1, regime="flat")
    assert replay(short, intraday_chain(AT), closing, COST).excluded == "assignment_risk"


def test_two_legs_pay_both_sides():
    vertical = TRADE.model_copy(update={"short_symbol": "C105", "strategy": "bull_call"})
    result = replay(vertical, intraday_chain(AT), intraday_chain(END), COST)
    assert result.pnl == pytest.approx(-26.6)


def test_duplicate_forecasts_rejected(db_session):
    with pytest.raises(ValueError, match="Duplicate"):
        backtest(db_session, OWNER, "SPY", "bias", [TRADE, TRADE], COST,
                 first_test=AT, window=timedelta(hours=1), folds=1, as_of=AT+timedelta(hours=1))
