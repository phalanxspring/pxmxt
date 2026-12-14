from datetime import date, datetime, timezone

import pytest

from tests.support.market_quality import standard_contract_metadata

from app.analytics.scanner import scan_opportunities
from app.data.options import OptionChain, OptionContract, OptionQuote


@pytest.fixture
def sample_chain():
    expiration = date(2027, 1, 4)
    now = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)

    quotes = []

    contracts = [
        ("P90", "put", 90, 1.00, 1.10),
        ("P95", "put", 95, 1.50, 1.60),
        ("P100", "put", 100, 2.50, 2.60),
        ("C100", "call", 100, 2.50, 2.60),
        ("C105", "call", 105, 1.50, 1.60),
        ("C110", "call", 110, 1.00, 1.10),
    ]

    for symbol, option_type, strike, bid, ask in contracts:
        contract = OptionContract(
            underlying_symbol="SPY",
            contract_symbol=symbol,
            option_type=option_type,
            strike=strike,
            expiration=expiration,
            multiplier=100,
            metadata=standard_contract_metadata("SPY"),
        )

        quotes.append(
            OptionQuote(
                contract=contract,
                bid=bid,
                ask=ask,
                volume=500,
                open_interest=2000,
                implied_volatility=0.25,
                underlying_price=100,
                quote_timestamp=now,
                source="test",
            )
        )

    chain = OptionChain(
        underlying_symbol="SPY",
        underlying_price=100,
        as_of=now,
        contracts=quotes,
    )

    return chain, now


def test_scanner_finds_all_four_strategies(sample_chain):
    chain, now = sample_chain

    opportunities = scan_opportunities(
        chain,
        min_volume=0,
        min_open_interest=0,
        now=now,
    )

    strategies_found = {
        opportunity.strategy
        for opportunity in opportunities
    }

    assert strategies_found == {
        "bull_put",
        "bear_call",
        "bull_call",
        "bear_put",
    }


@pytest.mark.parametrize(
    ("strategy", "expected_long", "expected_short"),
    [
        ("bull_put", 90, 95),
        ("bear_call", 110, 105),
        ("bull_call", 100, 105),
        ("bear_put", 100, 95),
    ],
)
def test_scanner_selects_correct_strikes(
    sample_chain,
    strategy,
    expected_long,
    expected_short,
):
    chain, now = sample_chain

    opportunities = scan_opportunities(
        chain,
        strategies=(strategy,),
        min_volume=0,
        min_open_interest=0,
        now=now,
    )

    assert opportunities

    candidate = next(
        opportunity
        for opportunity in opportunities
        if (
            opportunity.long_quote.contract.strike == expected_long
            and opportunity.short_quote.contract.strike == expected_short
        )
    )

    assert candidate.long_quote.contract.strike == expected_long
    assert candidate.short_quote.contract.strike == expected_short


def test_scanner_uses_executable_bid_ask_prices(sample_chain):
    chain, now = sample_chain

    opportunities = scan_opportunities(
        chain,
        strategies=("bull_put",),
        min_volume=0,
        min_open_interest=0,
        now=now,
    )

    candidate = next(
        opportunity
        for opportunity in opportunities
        if (
            opportunity.long_quote.contract.strike == 90
            and opportunity.short_quote.contract.strike == 95
        )
    )

    assert candidate.analysis.long_premium == 1.10
    assert candidate.analysis.short_premium == 1.50
    assert candidate.analysis.net_credit == pytest.approx(0.40)


def test_scanner_scales_greeks_by_contract_multiplier(sample_chain):
    chain, now = sample_chain

    opportunities = scan_opportunities(
        chain,
        strategies=("bull_put",),
        min_volume=0,
        min_open_interest=0,
        now=now,
    )

    candidate = opportunities[0]

    for metric, value in candidate.greeks_per_share.items():
        assert candidate.greeks_total[metric] == pytest.approx(
            value * 100
        )


def test_scanner_skips_missing_implied_volatility(sample_chain):
    chain, now = sample_chain

    modified_quotes = [
        quote.model_copy(
            update={"implied_volatility": None}
        )
        if quote.contract.contract_symbol == "P90"
        else quote
        for quote in chain.contracts
    ]

    modified_chain = chain.model_copy(
        update={"contracts": modified_quotes}
    )

    opportunities = scan_opportunities(
        modified_chain,
        strategies=("bull_put",),
        min_volume=0,
        min_open_interest=0,
        now=now,
    )

    assert all(
        opportunity.long_quote.contract.contract_symbol != "P90"
        and opportunity.short_quote.contract.contract_symbol != "P90"
        for opportunity in opportunities
    )


def test_scanner_rejects_naive_current_time(sample_chain):
    chain, _ = sample_chain

    naive_now = datetime(2026, 12, 3, 12, 0)

    with pytest.raises(ValueError):
        scan_opportunities(
            chain,
            now=naive_now,
        )


def test_scanner_includes_probability_of_profit(sample_chain):
    chain, now = sample_chain

    opportunities = scan_opportunities(
        chain,
        min_volume=0,
        min_open_interest=0,
        now=now,
    )

    assert opportunities

    for opportunity in opportunities:
        assert 0.0 <= opportunity.probability_of_profit <= 1.0
        assert opportunity.probability_volatility > 0.0


def test_credit_spread_probability_direction(sample_chain):
    chain, now = sample_chain

    opportunities = scan_opportunities(
        chain,
        strategies=("bull_put", "bear_call"),
        min_volume=0,
        min_open_interest=0,
        now=now,
    )

    assert opportunities

    for opportunity in opportunities:
        assert opportunity.probability_of_profit > 0.5


def test_scanner_probability_uses_interpolated_volatility(sample_chain):
    chain, now = sample_chain

    opportunities = scan_opportunities(
        chain,
        min_volume=0,
        min_open_interest=0,
        now=now,
    )

    assert opportunities

    for opportunity in opportunities:
        long_iv = opportunity.long_quote.implied_volatility
        short_iv = opportunity.short_quote.implied_volatility

        assert opportunity.probability_volatility == pytest.approx(
            (long_iv + short_iv) / 2
        )


def test_expiry_thresholds(sample_chain):
    from math import log, sqrt
    from statistics import NormalDist
    chain,now=sample_chain
    for row in scan_opportunities(chain,min_volume=0,min_open_interest=0,now=now):
        t=row.expiration_timing.time_to_expiry
        def below(k):
            return NormalDist().cdf((log(k/100)+.25**2*t/2)/(.25*sqrt(t)))
        short=row.short_quote.contract.strike
        long=row.long_quote.contract.strike
        zero=below(min(long,short)) if row.strategy.endswith("call") else 1-below(max(long,short))
        maximum=1-below(short) if row.strategy.startswith("bull") else below(short)
        assert row.worthless_probability==pytest.approx(zero)
        assert row.max_profit_probability==pytest.approx(maximum)
