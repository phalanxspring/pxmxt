from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from tests.support.market_quality import standard_contract_metadata

from app.market_time import exchange_date
from app.data.filters import filter_chain
from app.data.options import OptionChain, OptionContract, OptionQuote
from app.analytics.scanner import scan_opportunities


@pytest.mark.parametrize("stamp, expected", [
    ("2026-12-08T00:00:00+00:00", date(2026, 12, 7)),
    ("2026-12-08T04:59:00+00:00", date(2026, 12, 7)),
    ("2026-12-08T05:00:00+00:00", date(2026, 12, 8)),
    ("2026-07-08T00:00:00+00:00", date(2026, 7, 7)),
    ("2026-07-08T03:59:00+00:00", date(2026, 7, 7)),
    ("2026-07-08T04:00:00+00:00", date(2026, 7, 8)),
])
def test_exchange_date_boundaries(stamp, expected):
    instant = datetime.fromisoformat(stamp)
    for zone in (timezone.utc, ZoneInfo("Pacific/Honolulu"), ZoneInfo("America/New_York")):
        assert exchange_date(instant.astimezone(zone)) == expected


def test_naive_timestamp_rejected():
    with pytest.raises(ValueError, match="timezone"):
        exchange_date(datetime(2026, 12, 8))


def make_chain(now, expiration, quote_time=None):
    quotes = []
    for strike, bid in ((90, 1.0), (95, 2.0)):
        quotes.append(OptionQuote(
            contract=OptionContract(underlying_symbol="SPY", contract_symbol=f"P{strike}", option_type="put", strike=strike, expiration=expiration, metadata=standard_contract_metadata("SPY")),
            bid=bid, ask=bid+0.05, volume=500, open_interest=2000,
            implied_volatility=0.25, quote_timestamp=quote_time or now,
        ))
    return OptionChain(underlying_symbol="SPY", underlying_price=100, as_of=now, contracts=quotes)


@pytest.mark.parametrize("days", [7, 60])
def test_filter_and_scanner_exchange_dte(days):
    now = datetime(2026, 12, 8, 1, tzinfo=timezone.utc)
    expiration = date(2026, 12, 7) + timedelta(days=days)
    chain = make_chain(now, expiration)
    assert len(filter_chain(chain, now=now, min_dte=days, max_dte=days)) == 2
    result = scan_opportunities(chain, now=now, strategies=("bull_put",), min_dte=days, max_dte=days)
    assert len(result) == 1
    assert result == scan_opportunities(chain, now=now.astimezone(ZoneInfo("Pacific/Honolulu")), strategies=("bull_put",), min_dte=days, max_dte=days)
    assert not filter_chain(chain, now=now, reference_date=now.date(), min_dte=days, max_dte=days)


def test_fall_back_quote_age_is_absolute():
    zone = ZoneInfo("America/New_York")
    old = datetime(2026, 11, 1, 1, 30, tzinfo=zone, fold=0)
    now = datetime(2026, 11, 1, 1, 30, tzinfo=zone, fold=1)
    chain = make_chain(now, date(2026, 12, 1), old)
    assert not filter_chain(chain, now=now)
    assert len(filter_chain(chain, now=now, max_quote_age_seconds=3600)) == 2


def test_spring_forward_quote_age_is_absolute():
    zone = ZoneInfo("America/New_York")
    old = datetime(2026, 3, 8, 1, 59, 55, tzinfo=zone)
    now = datetime(2026, 3, 8, 3, 0, 5, tzinfo=zone)
    chain = make_chain(now, date(2026, 4, 1), old)
    assert len(filter_chain(chain, now=now, max_quote_age_seconds=10)) == 2
    assert not filter_chain(chain, now=now, max_quote_age_seconds=9)


@pytest.mark.parametrize("kind", ["greeks", "risk", "stress", "multi"])
def test_default_valuation_matches_exchange_date(monkeypatch, kind):
    from app.analytics import portfolio, portfolio_risk_report, stress
    day = date(2026, 12, 7)
    expiration = day + timedelta(days=30)
    leg = portfolio.OptionLeg("TEST", "call", "long", 100.0, expiration, 1, entry_price=2.0)
    book = portfolio.Portfolio(positions=(portfolio.OpenPosition(
        position_id="P1", strategy="long_call", legs=(leg,),
    ),))
    data = {f"TEST|call|100.0|{expiration.isoformat()}": {"spot": 100.0, "volatility": 0.25}}
    scenario = stress.StressScenario("shock", -5.0, 0.05)
    multi = stress.MultiUnderlyingStressScenario(
        name="shock", underlying_stresses=(stress.UnderlyingStress("TEST", -5.0, 0.05),),
    )
    module, fn, extra = {
        "greeks": (portfolio, portfolio.calculate_portfolio_greeks, {}),
        "risk": (portfolio_risk_report, portfolio_risk_report.build_portfolio_risk_report, {"stress_scenarios": (scenario,)}),
        "stress": (stress, stress.stress_test_portfolio, {"scenario": scenario}),
        "multi": (stress, stress.stress_test_portfolio_multi, {"scenario": multi}),
    }[kind]
    calls = []
    def clock():
        calls.append(True)
        return day
    monkeypatch.setattr(module, "exchange_date", clock)
    default = fn(book, market_data=data, **extra)
    assert len(calls) == 1
    explicit = fn(book, market_data=data, valuation_date=day, **extra)
    assert default == explicit
    assert len(calls) == 1
    different = fn(book, market_data=data, valuation_date=day + timedelta(days=1), **extra)
    assert different != explicit
    assert len(calls) == 1
