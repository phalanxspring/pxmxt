from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.analytics.portfolio import (
    OptionLeg,
    OpenPosition,
    Portfolio,
)
from app.analytics.scenario_comparison import (
    compare_stress_scenarios,
)
from app.analytics.stress import (
    StressScenario,
    UnderlyingStress,
    MultiUnderlyingStressScenario,
)
from app.data.options import OptionContract
from tests.support.market_quality import (
    standard_contract_metadata,
)

import app.analytics.scenario_comparison as comparison_module


UTC = timezone.utc
EASTERN = ZoneInfo("America/New_York")

EXPIRATION = date(2026, 12, 11)
CUTOFF = datetime(2026, 12, 11, 21, tzinfo=UTC)

STRATEGIES = {
    "long_call": (("call", "long", 100.0),),
    "short_call": (("call", "short", 100.0),),
    "long_put": (("put", "long", 100.0),),
    "short_put": (("put", "short", 100.0),),
    "bull_put": (
        ("put", "long", 95.0),
        ("put", "short", 100.0),
    ),
    "bear_call": (
        ("call", "long", 105.0),
        ("call", "short", 100.0),
    ),
    "bull_call": (
        ("call", "long", 100.0),
        ("call", "short", 105.0),
    ),
    "bear_put": (
        ("put", "long", 100.0),
        ("put", "short", 95.0),
    ),
}


def make_portfolio(
    strategy="long_call",
    *,
    expiration=EXPIRATION,
):
    legs = []
    market_data = {}

    for option_type, side, strike in STRATEGIES[strategy]:
        contract = OptionContract(
            underlying_symbol="SPY",
            contract_symbol=(
                f"SPY-{expiration}-{option_type}-{strike}"
            ),
            option_type=option_type,
            strike=strike,
            expiration=expiration,
            multiplier=100,
            metadata=standard_contract_metadata("SPY"),
        )

        leg = OptionLeg.from_contract(
            contract,
            side=side,
            quantity=2,
            entry_price=1.0,
        )

        legs.append(leg)

        key = (
            f"SPY|{option_type}|{strike}|"
            f"{expiration.isoformat()}"
        )

        market_data[key] = {
            "spot": 100.0,
            "volatility": 0.30,
            "risk_free_rate": 0.04,
            "dividend_yield": 0.01,
        }

    portfolio = Portfolio(
        positions=(
            OpenPosition(
                position_id=f"P-{expiration}",
                strategy=strategy,
                legs=tuple(legs),
            ),
        ),
    )

    return portfolio, market_data


def make_scenario(name, interface, seconds):
    if interface == "single":
        return StressScenario(
            name=name,
            underlying_change_pct=2.0,
            volatility_change=0.0,
            seconds_forward=seconds,
        )

    return MultiUnderlyingStressScenario(
        name=name,
        underlying_stresses=(
            UnderlyingStress("SPY", 2.0, 0.0),
        ),
        seconds_forward=seconds,
    )


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize("interface", ["single", "multi"])
def test_provenance_matrix(strategy, dte, interface):
    portfolio, market_data = make_portfolio(strategy)

    evaluated_at = CUTOFF - timedelta(
        days=dte,
        minutes=30,
    )

    remaining = (
        CUTOFF - evaluated_at
    ).total_seconds()

    scenarios = (
        make_scenario("before", interface, remaining - 1),
        make_scenario("at", interface, remaining),
        make_scenario("after", interface, remaining + 1),
    )

    result = compare_stress_scenarios(
        portfolio,
        market_data=market_data,
        scenarios=scenarios,
        evaluated_at=evaluated_at,
    )

    entries = {
        entry.scenario_name: entry
        for entry in result.comparisons
    }

    leg_count = len(STRATEGIES[strategy])

    assert result.evaluated_at == evaluated_at
    assert result.scenario_count == 3

    assert entries["before"].expiration_crossing_count == 0
    assert entries["at"].expiration_crossing_count == leg_count
    assert entries["after"].expiration_crossing_count == leg_count

    assert entries["before"].stressed_at == (
        CUTOFF - timedelta(seconds=1)
    )
    assert entries["at"].stressed_at == CUTOFF
    assert entries["after"].stressed_at == (
        CUTOFF + timedelta(seconds=1)
    )

    assert result.scenarios_with_expiration_crossings == 2
    assert result.max_expiration_crossing_count == leg_count

    for entry in result.comparisons:
        assert entry.evaluated_at == evaluated_at
        assert entry.current_value == pytest.approx(
            result.current_value
        )
        assert entry.pnl_change == pytest.approx(
            entry.stressed_value - entry.current_value
        )

    pnl_values = [
        entry.pnl_change
        for entry in result.comparisons
    ]

    assert pnl_values == sorted(pnl_values)

    assert result.worst_scenario == result.comparisons[0]
    assert result.best_scenario == result.comparisons[-1]


def test_mixed_interfaces_and_partial_expiration():
    first, first_data = make_portfolio()

    second, second_data = make_portfolio(
        expiration=date(2026, 12, 14),
    )

    portfolio = Portfolio(
        positions=first.positions + second.positions,
    )

    evaluated_at = CUTOFF - timedelta(minutes=30)

    result = compare_stress_scenarios(
        portfolio,
        market_data={**first_data, **second_data},
        scenarios=(
            make_scenario("before", "single", 1799),
            make_scenario("partial", "multi", 1800),
            make_scenario("complete", "single", 261000),
        ),
        evaluated_at=evaluated_at,
    )

    entries = {
        entry.scenario_name: entry
        for entry in result.comparisons
    }

    assert entries["before"].expiration_crossing_count == 0
    assert entries["partial"].expiration_crossing_count == 1
    assert entries["complete"].expiration_crossing_count == 2

    assert result.scenarios_with_expiration_crossings == 2
    assert result.max_expiration_crossing_count == 2


def test_timezone_equivalence():
    portfolio, market_data = make_portfolio()

    evaluated_at = CUTOFF - timedelta(minutes=30)

    kwargs = {
        "market_data": market_data,
        "scenarios": (
            make_scenario("crossing", "single", 1800),
        ),
    }

    utc_result = compare_stress_scenarios(
        portfolio,
        evaluated_at=evaluated_at,
        **kwargs,
    )

    eastern_result = compare_stress_scenarios(
        portfolio,
        evaluated_at=evaluated_at.astimezone(EASTERN),
        **kwargs,
    )

    assert utc_result == eastern_result
    assert eastern_result.evaluated_at.tzinfo == UTC


def test_legacy_timing_remains_unknown():
    portfolio, market_data = make_portfolio()

    valuation_date = date(2026, 12, 10)

    result = compare_stress_scenarios(
        portfolio,
        market_data=market_data,
        scenarios=(
            StressScenario("legacy", 0.0, 0.0),
        ),
        valuation_date=valuation_date,
    )

    assert result.valuation_date == valuation_date
    assert result.evaluated_at is None
    assert result.scenarios_with_expiration_crossings is None
    assert result.max_expiration_crossing_count is None

    entry = result.comparisons[0]

    assert entry.evaluated_at is None
    assert entry.stressed_at is None
    assert entry.expiration_crossing_count is None


@pytest.mark.parametrize("interface", ["single", "multi"])
def test_empty_portfolio_provenance(interface):
    evaluated_at = CUTOFF - timedelta(minutes=30)

    result = compare_stress_scenarios(
        Portfolio(positions=()),
        market_data={},
        scenarios=(
            make_scenario("empty", interface, 1800),
        ),
        evaluated_at=evaluated_at,
    )

    assert result.evaluated_at == evaluated_at
    assert result.position_count == 0
    assert result.scenarios_with_expiration_crossings == 0
    assert result.max_expiration_crossing_count == 0
    assert result.comparisons[0].expiration_crossing_count == 0
    assert result.current_value == 0.0


@pytest.mark.parametrize(
    "defect, message",
    [
        ("evaluation", "inconsistent"),
        ("missing", "omitted"),
        ("backwards", "before"),
    ],
)
def test_inconsistent_stress_provenance_rejected(
    monkeypatch,
    defect,
    message,
):
    portfolio, market_data = make_portfolio()

    evaluated_at = CUTOFF - timedelta(minutes=30)

    original = comparison_module.stress_test_portfolio

    def corrupted_result(*args, **kwargs):
        result = original(*args, **kwargs)

        if defect == "evaluation":
            return replace(
                result,
                evaluated_at=evaluated_at - timedelta(seconds=1),
            )

        if defect == "missing":
            return replace(result, stressed_at=None)

        return replace(
            result,
            stressed_at=evaluated_at - timedelta(seconds=1),
        )

    monkeypatch.setattr(
        comparison_module,
        "stress_test_portfolio",
        corrupted_result,
    )

    with pytest.raises(ValueError, match=message):
        compare_stress_scenarios(
            portfolio,
            market_data=market_data,
            scenarios=(
                make_scenario("invalid", "single", 1800),
            ),
            evaluated_at=evaluated_at,
        )
