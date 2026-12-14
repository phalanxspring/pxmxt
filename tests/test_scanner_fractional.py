from datetime import date, datetime, timezone
from unittest.mock import patch

import pytest

from app.analytics import scanner
from app.data.options import OptionChain, OptionContract, OptionQuote
from tests.support.market_quality import standard_contract_metadata


def make_chain(now, strategy="bull_put", symbol="SPY", expiry=date(2026, 12, 8)):
    kind = "put" if strategy in ("bull_put", "bear_put") else "call"
    premiums = (1., 2.) if kind == "put" else (2., 1.)
    quotes = [
        OptionQuote(
            contract=OptionContract(
                underlying_symbol=symbol, contract_symbol=f"{kind}{strike}",
                option_type=kind, strike=strike, expiration=expiry,
                metadata=standard_contract_metadata(symbol),
            ),
            bid=premium, ask=premium + .05, volume=500,
            open_interest=2000, implied_volatility=.25, quote_timestamp=now,
        )
        for strike, premium in zip((95, 100), premiums)
    ]
    return OptionChain(underlying_symbol=symbol, underlying_price=100,
                       as_of=now, contracts=quotes)


def scan(now, strategy="bull_put", **kwargs):
    return scanner.scan_opportunities(
        make_chain(now, strategy), strategies=(strategy,), now=now,
        min_dte=0, max_dte=0,
        return_diagnostics=True, **kwargs,
    )


@pytest.mark.parametrize("strategy", scanner.SUPPORTED_STRATEGIES)
def test_fractional_time_reaches_all_models(strategy):
    now = datetime(2026, 12, 8, 20, 0, tzinfo=timezone.utc)
    with patch.object(scanner, "black_scholes", wraps=scanner.black_scholes) as pricing, \
         patch.object(scanner, "calculate_probability_of_profit",
                      wraps=scanner.calculate_probability_of_profit) as pop, \
         patch.object(scanner, "calculate_expected_value",
                      wraps=scanner.calculate_expected_value) as ev:
        result = scan(now, strategy, commission_per_contract_per_leg=.65)
    assert len(result.opportunities) == 1
    expected = 3600 / (365 * 86400)

    opportunity = result.opportunities[0]
    timing = opportunity.expiration_timing

    assert timing.evaluated_at == now
    assert timing.valuation_expiry_at == datetime(
        2026, 12, 8, 21, tzinfo=timezone.utc
    )
    assert timing.calendar_dte == 0
    assert timing.remaining_seconds == 3600
    assert timing.fractional_days == 3600 / 86400
    assert timing.time_to_expiry == expected
    assert not timing.expired

    assert pricing.call_count == 2
    assert all(call.args[3] == expected for call in pricing.call_args_list)
    # Gross and net break-even calls plus the distinct expiry thresholds.
    strikes = {opportunity.short_quote.contract.strike}
    if strategy in ("bull_call","bear_put"):
        strikes.add(opportunity.long_quote.contract.strike)
    assert pop.call_count == 2 + len(strikes)
    assert strikes <= {call.kwargs["breakeven"] for call in pop.call_args_list}
    assert all(call.kwargs["time_to_expiry"] == expected for call in pop.call_args_list)
    assert ev.call_args.kwargs["time_to_expiry"] == expected
    assert result.diagnostics.evaluated_pair_count == 1
    assert result.diagnostics.rejected_pair_count == 0


@pytest.mark.parametrize("minute", [0, 1])
def test_expired_contracts_never_reach_pricing(minute):
    now = datetime(2026, 12, 8, 21, minute, tzinfo=timezone.utc)
    with patch.object(scanner, "black_scholes") as pricing:
        result = scan(now)
    pricing.assert_not_called()
    assert result.opportunities == ()
    assert result.diagnostics.potential_pair_count == 0
    assert result.diagnostics.expiration_rejection_counts.expired_count == 2


def test_remaining_time_gate():
    now = datetime(2026, 12, 8, 20, 59, tzinfo=timezone.utc)
    result = scan(now, minimum_remaining_seconds=61)
    assert result.opportunities == ()
    assert result.diagnostics.expiration_rejection_counts.insufficient_remaining_time_count == 2


def test_unsupported_product_no_fallback():
    now = datetime(2026, 12, 8, 20, 0, tzinfo=timezone.utc)
    result = scanner.scan_opportunities(
        make_chain(now, symbol="TEST"), now=now, min_dte=0,
        return_diagnostics=True,
    )
    assert result.opportunities == ()
    assert result.diagnostics.expiration_rejection_counts.unsupported_contract_count == 2


def test_mandatory_fractional_valuation_diagnostics():
    now = datetime(2026, 12, 8, 20, 0, tzinfo=timezone.utc)
    result = scanner.scan_opportunities(
        make_chain(now), now=now, min_dte=0, return_diagnostics=True,
    )
    assert len(result.opportunities) == 2
    assert {item.strategy for item in result.opportunities} == {
        "bull_put", "bear_put",
    }
    assert result.diagnostics.expiration_rejection_counts is not None
    assert result.diagnostics.potential_pair_count == 2
    assert result.diagnostics.evaluated_pair_count == 2
    assert result.diagnostics.successful_opportunity_count == 2
    assert result.diagnostics.rejected_pair_count == 0


def test_opportunity_preserves_authoritative_timing_object():
    now = datetime(2026, 12, 8, 20, 0, tzinfo=timezone.utc)

    original_filter = scanner.filter_chain_by_expiration
    captured = []

    def capture_filter(*args, **kwargs):
        result = original_filter(*args, **kwargs)
        captured.extend(result.eligible)
        return result

    with patch.object(
        scanner,
        "filter_chain_by_expiration",
        side_effect=capture_filter,
    ):
        result = scan(now)

    assert len(result.opportunities) == 1

    opportunity = result.opportunities[0]

    authoritative = next(
        item.timing
        for item in captured
        if item.quote.contract.contract_symbol
        == opportunity.long_quote.contract.contract_symbol
    )

    assert opportunity.expiration_timing is authoritative


def test_legacy_valuation_toggle_is_removed():
    now = datetime(2026, 12, 8, 20, 0, tzinfo=timezone.utc)
    with pytest.raises(TypeError, match="fractional_expiration"):
        scanner.scan_opportunities(make_chain(now), now=now, fractional_expiration=False)
