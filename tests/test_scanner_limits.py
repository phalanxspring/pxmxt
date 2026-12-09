"""Tests for scanner grouping and computational workload limits."""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from tests.support.market_quality import standard_contract_metadata

from app.analytics import scanner
from app.analytics.scanner import scan_opportunities
from app.data.options import (
    OptionChain,
    OptionContract,
    OptionQuote,
)
from app.services.opportunity_limits import (
    OpportunityResourceLimitError,
)


NOW = datetime(
    2026, 12, 7, 20, 0,
    tzinfo=timezone.utc,
)


def make_quote(
    symbol,
    strike,
    *,
    option_type="put",
    dte=30,
    multiplier=100,
    bid=1.0,
    ask=1.1,
    volume=500,
    open_interest=2000,
    implied_volatility=0.25,
    age_seconds=0,
):
    """Create a synthetic option quote."""

    return OptionQuote(
        contract=OptionContract(
            underlying_symbol="SPY",
            contract_symbol=symbol,
            option_type=option_type,
            strike=strike,
            expiration=(
                NOW.date() + timedelta(days=dte)
            ),
            multiplier=multiplier,
            metadata=standard_contract_metadata("SPY"),
        ),
        bid=bid,
        ask=ask,
        bid_size=20,
        ask_size=20,
        volume=volume,
        open_interest=open_interest,
        implied_volatility=implied_volatility,
        underlying_price=100.0,
        quote_timestamp=(
            NOW - timedelta(seconds=age_seconds)
        ),
        source="test",
    )


def make_chain(quotes):
    """Create a synthetic option chain."""

    return OptionChain(
        underlying_symbol="SPY",
        underlying_price=100.0,
        as_of=NOW,
        contracts=list(quotes),
    )


def make_put_quotes(count=3):
    """Create compatible puts with increasing premiums."""

    return [
        make_quote(
            f"P{index}",
            80 + index,
            bid=1.0 + index * 0.25,
            ask=1.1 + index * 0.25,
        )
        for index in range(count)
    ]


def scan(chain, **kwargs):
    """Run the scanner using a deterministic timestamp."""

    options = {
        "strategies": ("bull_put",),
        "now": NOW,
    }

    options.update(kwargs)

    return scan_opportunities(
        chain,
        **options,
    )


def test_scanner_accepts_workload_below_limit():
    chain = make_chain(
        make_put_quotes(3)
    )

    results = scan(
        chain,
        max_pair_evaluations=4,
    )

    assert len(results) == 3


def test_scanner_accepts_workload_at_limit():
    chain = make_chain(
        make_put_quotes(3)
    )

    results = scan(
        chain,
        max_pair_evaluations=3,
    )

    assert len(results) == 3


def test_scanner_rejects_workload_above_limit():
    chain = make_chain(
        make_put_quotes(3)
    )

    with pytest.raises(
        OpportunityResourceLimitError,
        match="3 pairs.*limit of 2",
    ):
        scan(
            chain,
            max_pair_evaluations=2,
        )


def test_scanner_limit_is_optional():
    chain = make_chain(
        make_put_quotes(6)
    )

    unlimited = scan(chain)

    explicit_none = scan(
        chain,
        max_pair_evaluations=None,
    )

    bounded = scan(
        chain,
        max_pair_evaluations=15,
    )

    assert unlimited == explicit_none
    assert unlimited == bounded
    assert len(unlimited) == 15


@pytest.mark.parametrize(
    "limit",
    [
        0,
        -1,
        True,
        False,
        1.5,
        "100",
        float("inf"),
        float("nan"),
    ],
)
def test_scanner_rejects_invalid_workload_limits(
    limit,
):
    chain = make_chain(
        make_put_quotes(3)
    )

    with pytest.raises(
        ValueError,
        match="max_pair_evaluations",
    ):
        scan(
            chain,
            max_pair_evaluations=limit,
        )


def test_scanner_counts_multiple_strategies_separately():
    chain = make_chain(
        make_put_quotes(3)
    )

    strategies = (
        "bull_put",
        "bear_put",
    )

    with pytest.raises(
        OpportunityResourceLimitError,
        match="6 pairs.*limit of 5",
    ):
        scan(
            chain,
            strategies=strategies,
            max_pair_evaluations=5,
        )

    results = scan(
        chain,
        strategies=strategies,
        max_pair_evaluations=6,
    )

    assert len(results) == 6

    assert {
        item.strategy
        for item in results
    } == {
        "bull_put",
        "bear_put",
    }


def test_scanner_groups_by_expiration():
    chain = make_chain([
        make_quote("P30A", 90, dte=30),
        make_quote("P45A", 90, dte=45),
        make_quote(
            "P30B",
            95,
            dte=30,
            bid=2.0,
            ask=2.1,
        ),
        make_quote(
            "P45B",
            95,
            dte=45,
            bid=2.0,
            ask=2.1,
        ),
    ])

    results = scan(
        chain,
        max_pair_evaluations=2,
    )

    assert len(results) == 2

    for item in results:
        assert (
            item.long_quote.contract.expiration
            == item.short_quote.contract.expiration
        )

    with pytest.raises(
        OpportunityResourceLimitError,
        match="2 pairs.*limit of 1",
    ):
        scan(
            chain,
            max_pair_evaluations=1,
        )


def test_scanner_rejects_unsupported_multipliers_before_pair_budget():
    chain = make_chain([
        make_quote(
            "P100A",
            90,
            multiplier=100,
        ),
        make_quote(
            "P10A",
            90,
            multiplier=10,
        ),
        make_quote(
            "P100B",
            95,
            multiplier=100,
            bid=2.0,
            ask=2.1,
        ),
        make_quote(
            "P10B",
            95,
            multiplier=10,
            bid=2.0,
            ask=2.1,
        ),
    ])

    strict = scan(chain, max_pair_evaluations=1, return_diagnostics=True)
    assert len(strict.opportunities) == 1
    assert strict.opportunities[0].analysis.multiplier == 100
    assert strict.diagnostics.expiration_rejection_counts.unsupported_contract_count == 2
    assert strict.diagnostics.filtered_contract_count == 2
    assert strict.diagnostics.potential_pair_count == 1
    assert strict.diagnostics.evaluated_pair_count == 1
    assert strict.diagnostics.rejected_pair_count == 0


def test_scanner_counts_only_selected_option_types():
    puts = make_put_quotes(2)

    calls = [
        make_quote(
            f"C{index}",
            100 + index,
            option_type="call",
        )
        for index in range(10)
    ]

    chain = make_chain(
        puts + calls
    )

    results = scan(
        chain,
        strategies=("bull_put",),
        max_pair_evaluations=1,
    )

    assert len(results) == 1

    assert results[0].strategy == "bull_put"

    with pytest.raises(
        OpportunityResourceLimitError,
        match="46 pairs.*limit of 45",
    ):
        scan(
            chain,
            strategies=(
                "bull_put",
                "bear_call",
            ),
            max_pair_evaluations=45,
        )


def test_scanner_counts_all_four_strategies():
    puts = make_put_quotes(3)

    calls = [
        make_quote(
            f"C{index}",
            100 + index,
            option_type="call",
            bid=2.0 - index * 0.25,
            ask=2.1 - index * 0.25,
        )
        for index in range(3)
    ]

    chain = make_chain(
        puts + calls
    )

    strategies = (
        "bull_put",
        "bear_call",
        "bull_call",
        "bear_put",
    )

    with pytest.raises(
        OpportunityResourceLimitError,
        match="12 pairs.*limit of 11",
    ):
        scan(
            chain,
            strategies=strategies,
            max_pair_evaluations=11,
        )

    results = scan(
        chain,
        strategies=strategies,
        max_pair_evaluations=12,
    )

    assert len(results) == 12


@pytest.mark.parametrize(
    "quote_options",
    [
        {"age_seconds": 31},
        {"age_seconds": -1},
        {"volume": 49},
        {"volume": None},
        {"open_interest": 499},
        {"open_interest": None},
        {"bid": 1.0, "ask": 2.0},
        {"dte": 6},
        {"dte": 61},
    ],
)
def test_filtered_quotes_do_not_consume_pair_budget(
    quote_options,
):
    quotes = make_put_quotes(2)

    quotes.append(
        make_quote(
            "FILTERED",
            90,
            **quote_options,
        )
    )

    chain = make_chain(quotes)

    results = scan(
        chain,
        max_pair_evaluations=1,
    )

    assert len(results) == 1

    for item in results:
        assert (
            item.long_quote.contract.contract_symbol
            != "FILTERED"
        )

        assert (
            item.short_quote.contract.contract_symbol
            != "FILTERED"
        )


def test_missing_volatility_consumes_preflight_budget():
    quotes = make_put_quotes(2)

    quotes.append(
        make_quote(
            "NO_IV",
            90,
            implied_volatility=None,
        )
    )

    chain = make_chain(quotes)

    with pytest.raises(
        OpportunityResourceLimitError,
        match="3 pairs.*limit of 2",
    ):
        scan(
            chain,
            max_pair_evaluations=2,
        )

    results = scan(
        chain,
        max_pair_evaluations=3,
    )

    assert len(results) == 1


def test_scanner_handles_empty_chain():
    results = scan(
        make_chain([]),
        max_pair_evaluations=1,
    )

    assert results == []


def test_scanner_handles_single_contract():
    results = scan(
        make_chain(make_put_quotes(1)),
        max_pair_evaluations=1,
    )

    assert results == []


def test_scanner_handles_no_compatible_pairs():
    chain = make_chain([
        make_quote("P30", 90, dte=30),
        make_quote("P45", 90, dte=45),
        make_quote("P60", 90, dte=60),
    ])

    results = scan(
        chain,
        max_pair_evaluations=1,
    )

    assert results == []


def test_over_budget_scan_performs_no_analytics(
    monkeypatch,
):
    chain = make_chain(
        make_put_quotes(6)
    )

    functions = (
        "analyze_spread",
        "black_scholes",
        "combine_greeks",
        "calculate_probability_of_profit",
        "calculate_expected_value",
    )

    mocks = []

    for name in functions:
        mock = Mock(
            side_effect=AssertionError(
                f"{name} must not be called."
            )
        )

        monkeypatch.setattr(
            scanner,
            name,
            mock,
        )

        mocks.append(mock)

    with pytest.raises(
        OpportunityResourceLimitError,
        match="15 pairs.*limit of 14",
    ):
        scan(
            chain,
            max_pair_evaluations=14,
        )

    for mock in mocks:
        mock.assert_not_called()


def test_scanner_rejects_combined_workload_before_any_strategy(
    monkeypatch,
):
    chain = make_chain(
        make_put_quotes(3)
    )

    analytics = Mock(
        side_effect=AssertionError(
            "Analytics must not begin before "
            "all strategy workloads are validated."
        )
    )

    monkeypatch.setattr(
        scanner,
        "analyze_spread",
        analytics,
    )

    with pytest.raises(
        OpportunityResourceLimitError,
        match="6 pairs.*limit of 4",
    ):
        scan(
            chain,
            strategies=(
                "bull_put",
                "bear_put",
            ),
            max_pair_evaluations=4,
        )

    analytics.assert_not_called()


def test_grouped_scan_matches_independent_group_scans():
    first_group = [
        make_quote("A90", 90, dte=30),
        make_quote(
            "A95",
            95,
            dte=30,
            bid=2.0,
            ask=2.1,
        ),
    ]

    second_group = [
        make_quote(
            "B90",
            90,
            dte=45,
            multiplier=100,
        ),
        make_quote(
            "B95",
            95,
            dte=45,
            multiplier=100,
            bid=2.0,
            ask=2.1,
        ),
    ]

    combined_chain = make_chain([
        first_group[0],
        second_group[0],
        first_group[1],
        second_group[1],
    ])

    strategies = (
        "bull_put",
        "bear_put",
    )

    combined = scan(
        combined_chain,
        strategies=strategies,
        max_pair_evaluations=4,
    )

    independent = (
        scan(
            make_chain(first_group),
            strategies=strategies,
        )
        + scan(
            make_chain(second_group),
            strategies=strategies,
        )
    )

    independent.sort(
        key=lambda item: (
            -item.risk_reward_ratio,
            item.expiration,
            item.strategy,
            item.analysis.long_strike,
        )
    )

    assert len(combined) == 4
    assert combined == independent


def test_scanner_enforces_default_scale_pair_budget(
    monkeypatch,
):
    chain = make_chain(
        make_put_quotes(101)
    )

    analytics = Mock()

    monkeypatch.setattr(
        scanner,
        "analyze_spread",
        analytics,
    )

    with pytest.raises(
        OpportunityResourceLimitError,
        match="10100 pairs.*limit of 10000",
    ):
        scan(
            chain,
            strategies=(
                "bull_put",
                "bear_put",
            ),
            max_pair_evaluations=10000,
        )

    analytics.assert_not_called()


# SCANNER DIAGNOSTICS REGRESSION TESTS


def test_diagnostics_preserve_results_and_account_for_pairs():
    chain = make_chain(make_put_quotes(3))
    ordinary = scan(chain)
    result = scan(chain, return_diagnostics=True)
    counts = result.diagnostics
    assert isinstance(ordinary, list)
    assert result.opportunities == tuple(ordinary)
    assert counts.filtered_contract_count == 3
    assert counts.potential_pair_count == counts.evaluated_pair_count == 3
    assert counts.successful_opportunity_count == len(ordinary)
    assert counts.successful_opportunity_count + counts.rejected_pair_count == 3


def test_diagnostics_missing_volatility():
    quotes = list(make_put_quotes(3))
    quotes[0] = quotes[0].model_copy(update={"implied_volatility": None})
    result = scan(make_chain(quotes), return_diagnostics=True)
    counts = result.diagnostics
    assert counts.missing_implied_volatility_count == 2
    assert counts.evaluated_pair_count == 3
    assert counts.successful_opportunity_count + counts.rejected_pair_count == 3


def test_diagnostics_empty_chain():
    result = scan(make_chain([]), return_diagnostics=True)
    assert result.opportunities == ()
    assert result.diagnostics.evaluated_pair_count == 0
    assert result.diagnostics.rejected_pair_count == 0


def test_diagnostics_invalid_flag():
    with pytest.raises(ValueError):
        scan(make_chain(make_put_quotes(3)), return_diagnostics=1)
