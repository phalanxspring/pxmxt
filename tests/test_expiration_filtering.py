from datetime import datetime, date, timezone
from unittest.mock import patch

import pytest

from app.data.filters import filter_chain_by_expiration
from app.data.options import OptionChain, OptionContract, OptionQuote
from app.market_calendar import MarketCalendarError
from tests.support.market_quality import standard_contract_metadata


def chain_at(now, expiry=date(2026, 12, 8), symbol="SPY"):
    quote = OptionQuote(
        contract=OptionContract(underlying_symbol=symbol, contract_symbol="P95",
            option_type="put", strike=95, expiration=expiry,
            metadata=standard_contract_metadata(symbol)),
        bid=1, ask=1.05, volume=500, open_interest=2000,
        implied_volatility=0.25, quote_timestamp=now,
    )
    return OptionChain(underlying_symbol=symbol, underlying_price=100,
                       as_of=now, contracts=[quote])


@pytest.mark.parametrize("hour,minute,remaining", [(16,0,18000),(20,59,60),(21,0,0),(21,1,0)])
def test_same_day_cutoff(hour, minute, remaining):
    now = datetime(2026,12,8,hour,minute,tzinfo=timezone.utc)
    result = filter_chain_by_expiration(chain_at(now), now=now, min_dte=0)
    assert len(result.eligible) == int(remaining > 0)
    assert result.expired_count == int(remaining == 0)
    if remaining:
        assert result.eligible[0].timing.remaining_seconds == remaining


def test_minimum_remaining_boundary():
    now = datetime(2026,12,8,20,59,tzinfo=timezone.utc)
    for threshold in (59,60,61):
        result = filter_chain_by_expiration(chain_at(now), now=now,
            min_dte=0, minimum_remaining_seconds=threshold)
        assert len(result.eligible) == int(threshold <= 60)
        assert result.insufficient_remaining_time_count == int(threshold > 60)


def test_unsupported_and_closed_day():
    now = datetime(2026,12,8,16,tzinfo=timezone.utc)
    assert filter_chain_by_expiration(chain_at(now,symbol="TEST"),now=now,min_dte=0).unsupported_contract_count == 1
    assert filter_chain_by_expiration(chain_at(now,date(2026,12,12)),now=now,min_dte=0).invalid_expiration_count == 1


def test_calendar_failure_propagates():
    now = datetime(2026,12,8,16,tzinfo=timezone.utc)
    with patch("app.data.filters.resolve_expiration_timing",side_effect=MarketCalendarError("failure")):
        with pytest.raises(MarketCalendarError):
            filter_chain_by_expiration(chain_at(now),now=now,min_dte=0)


@pytest.mark.parametrize("threshold", [-1, True, float("nan"), float("inf"), "60"])
def test_invalid_threshold(threshold):
    now = datetime(2026,12,8,16,tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        filter_chain_by_expiration(chain_at(now),now=now,minimum_remaining_seconds=threshold)


def test_early_close():
    now = datetime(2026,11,27,18,tzinfo=timezone.utc)
    result = filter_chain_by_expiration(chain_at(now,now.date()),now=now,min_dte=0)
    assert result.expired_count == 1
