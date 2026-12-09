"""Fractional stress regression for standalone and vertical options."""

from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

from app.analytics.portfolio import (
    OptionLeg,
    OpenPosition,
    Portfolio,
)
from app.analytics.pricing import black_scholes
from app.analytics.stress import (
    StressScenario,
    UnderlyingStress,
    MultiUnderlyingStressScenario,
    stress_test_portfolio,
    stress_test_portfolio_multi,
)
from app.analytics.scenario_comparison import (
    compare_stress_scenarios,
)
from app.data.options import OptionContract
from app.expiration_time import ExpirationTiming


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


def make_portfolio(strategy):
    legs = []
    market_data = {}

    for option_type, side, strike in STRATEGIES[strategy]:
        contract = OptionContract(
            underlying_symbol="SPY",
            contract_symbol=f"TEST-{option_type}-{strike}",
            option_type=option_type,
            strike=strike,
            expiration=EXPIRATION,
            multiplier=100,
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
            f"{EXPIRATION.isoformat()}"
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
                position_id="TEST-001",
                strategy=strategy,
                legs=tuple(legs),
            ),
        ),
    )

    return portfolio, market_data


def fixed_timing(self, *, evaluated_at):
    """Isolate stress arithmetic from contract/calendar validation."""

    instant = evaluated_at.astimezone(UTC)

    return ExpirationTiming(
        evaluated_at=instant,
        valuation_expiry_at=CUTOFF,
        calendar_dte=(
            EXPIRATION - instant.astimezone(EASTERN).date()
        ).days,
        remaining_seconds=max(
            0.0,
            (CUTOFF - instant).total_seconds(),
        ),
    )


def run_stress(
    portfolio,
    market_data,
    evaluated_at,
    *,
    interface="single",
    price_change=2.0,
    volatility_change=0.05,
    days_forward=0,
):
    if interface == "single":
        return stress_test_portfolio(
            portfolio,
            market_data=market_data,
            scenario=StressScenario(
                "test",
                price_change,
                volatility_change,
                days_forward,
            ),
            evaluated_at=evaluated_at,
        )

    return stress_test_portfolio_multi(
        portfolio,
        market_data=market_data,
        scenario=MultiUnderlyingStressScenario(
            "test",
            (
                UnderlyingStress(
                    "SPY",
                    price_change,
                    volatility_change,
                ),
            ),
            days_forward,
        ),
        evaluated_at=evaluated_at,
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize("interface", ("single", "multi"))
def test_fractional_stress_matrix(strategy, dte, interface):
    portfolio, market_data = make_portfolio(strategy)

    evaluated_at = CUTOFF - timedelta(days=dte, hours=1)
    seconds = dte * 86400 + 3600
    expected_time = seconds / (365 * 86400)

    with patch.object(
        OptionLeg,
        "resolve_timing",
        fixed_timing,
    ):
        result = run_stress(
            portfolio,
            market_data,
            evaluated_at,
            interface=interface,
        )

    expected_current_total = 0.0
    expected_stressed_total = 0.0

    position = portfolio.positions[0]
    position_result = result.position_results[0]

    assert len(position_result.leg_results) == len(position.legs)

    for leg, actual in zip(
        position.legs,
        position_result.leg_results,
        strict=True,
    ):
        current = black_scholes(
            option_type=leg.option_type,
            spot=100.0,
            strike=leg.strike,
            time_to_expiry=expected_time,
            volatility=0.30,
            risk_free_rate=0.04,
            dividend_yield=0.01,
        ).price

        stressed = black_scholes(
            option_type=leg.option_type,
            spot=102.0,
            strike=leg.strike,
            time_to_expiry=expected_time,
            volatility=0.35,
            risk_free_rate=0.04,
            dividend_yield=0.01,
        ).price

        scale = leg.quantity * leg.multiplier
        if leg.side == "short":
            scale = -scale

        assert actual.current_option_price == pytest.approx(current)
        assert actual.stressed_option_price == pytest.approx(stressed)
        assert actual.current_position_value == pytest.approx(
            current * scale
        )
        assert actual.stressed_position_value == pytest.approx(
            stressed * scale
        )
        assert actual.pnl_change == pytest.approx(
            (stressed - current) * scale
        )

        expected_current_total += current * scale
        expected_stressed_total += stressed * scale

    assert result.position_count == 1
    assert result.current_value == pytest.approx(
        expected_current_total
    )
    assert result.stressed_value == pytest.approx(
        expected_stressed_total
    )
    assert result.pnl_change == pytest.approx(
        expected_stressed_total - expected_current_total
    )
    assert position_result.pnl_change == pytest.approx(
        result.pnl_change
    )

    if interface == "multi":
        assert len(result.underlying_results) == 1
        assert result.underlying_results[0].pnl_change == (
            pytest.approx(result.pnl_change)
        )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("interface", ("single", "multi"))
def test_neutral_zero_dte(strategy, interface):
    portfolio, market_data = make_portfolio(strategy)

    with patch.object(
        OptionLeg,
        "resolve_timing",
        fixed_timing,
    ):
        result = run_stress(
            portfolio,
            market_data,
            CUTOFF - timedelta(hours=1),
            interface=interface,
            price_change=0.0,
            volatility_change=0.0,
        )

    assert result.pnl_change == pytest.approx(0.0)


@pytest.mark.parametrize("interface", ("single", "multi"))
def test_one_microsecond_before_expiration(interface):
    portfolio, market_data = make_portfolio("long_call")

    with patch.object(
        OptionLeg,
        "resolve_timing",
        fixed_timing,
    ):
        result = run_stress(
            portfolio,
            market_data,
            CUTOFF - timedelta(microseconds=1),
            interface=interface,
            price_change=0.0,
            volatility_change=0.0,
        )

    assert result.current_value > 0
    assert result.pnl_change == pytest.approx(0.0)


@pytest.mark.parametrize("interface", ("single", "multi"))
@pytest.mark.parametrize("offset", (0, 1, 3600))
def test_expired_current_positions_are_rejected(interface, offset):
    portfolio, market_data = make_portfolio("bull_put")

    with patch.object(
        OptionLeg,
        "resolve_timing",
        fixed_timing,
    ):
        with pytest.raises(ValueError, match="requires reconciliation"):
            run_stress(
                portfolio,
                market_data,
                CUTOFF + timedelta(seconds=offset),
                interface=interface,
            )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("interface", ("single", "multi"))
def test_hypothetical_expiration_payoff(strategy, interface):
    portfolio, market_data = make_portfolio(strategy)

    with patch.object(
        OptionLeg,
        "resolve_timing",
        fixed_timing,
    ):
        result = run_stress(
            portfolio,
            market_data,
            CUTOFF - timedelta(hours=1),
            interface=interface,
            price_change=2.0,
            days_forward=1,
        )

    expected_total = 0.0

    for leg, actual in zip(
        portfolio.positions[0].legs,
        result.position_results[0].leg_results,
        strict=True,
    ):
        intrinsic = (
            max(102.0 - leg.strike, 0.0)
            if leg.option_type == "call"
            else max(leg.strike - 102.0, 0.0)
        )

        assert actual.stressed_option_price == pytest.approx(
            intrinsic
        )

        direction = 1 if leg.side == "long" else -1

        expected_total += (
            intrinsic
            * leg.quantity
            * leg.multiplier
            * direction
        )

    assert result.stressed_value == pytest.approx(expected_total)


@pytest.mark.parametrize("interface", ("single", "multi"))
def test_naive_timestamp_rejected(interface):
    portfolio, market_data = make_portfolio("long_call")

    with pytest.raises(ValueError, match="timezone"):
        run_stress(
            portfolio,
            market_data,
            datetime(2026, 12, 11, 15),
            interface=interface,
        )


@pytest.mark.parametrize("interface", ("single", "multi"))
def test_timezone_equivalence(interface):
    portfolio, market_data = make_portfolio("bear_call")
    instant = CUTOFF - timedelta(hours=1)

    with patch.object(
        OptionLeg,
        "resolve_timing",
        fixed_timing,
    ):
        utc_result = run_stress(
            portfolio,
            market_data,
            instant,
            interface=interface,
        )

        eastern_result = run_stress(
            portfolio,
            market_data,
            instant.astimezone(EASTERN),
            interface=interface,
        )

    assert utc_result == eastern_result


def test_conflicting_valuation_inputs_rejected():
    with pytest.raises(ValueError, match="mutually exclusive"):
        stress_test_portfolio(
            Portfolio(),
            market_data={},
            scenario=StressScenario("neutral", 0.0, 0.0),
            valuation_date=EXPIRATION,
            evaluated_at=CUTOFF,
        )


def test_missing_contract_metadata_rejected():
    leg = OptionLeg(
        underlying_symbol="SPY",
        option_type="call",
        side="long",
        strike=100.0,
        expiration=EXPIRATION,
        quantity=1,
    )

    portfolio = Portfolio(
        positions=(
            OpenPosition("missing", "long_call", (leg,)),
        ),
    )

    _, market_data = make_portfolio("long_call")

    with pytest.raises(ValueError, match="contract metadata"):
        run_stress(
            portfolio,
            market_data,
            CUTOFF - timedelta(hours=1),
        )


def test_fractional_scenario_comparison():
    portfolio, market_data = make_portfolio("bull_call")

    scenarios = (
        StressScenario("bullish", 2.0, 0.0),
        StressScenario("neutral", 0.0, 0.0),
        MultiUnderlyingStressScenario(
            "bearish",
            (UnderlyingStress("SPY", -2.0, 0.0),),
        ),
    )

    with patch.object(
        OptionLeg,
        "resolve_timing",
        fixed_timing,
    ):
        result = compare_stress_scenarios(
            portfolio,
            market_data=market_data,
            scenarios=scenarios,
            evaluated_at=CUTOFF - timedelta(hours=1),
        )

    assert result.scenario_count == 3
    assert result.worst_scenario.scenario_name == "bearish"
    assert result.best_scenario.scenario_name == "bullish"

    for entry in result.comparisons:
        assert entry.current_value == pytest.approx(
            result.current_value
        )

    neutral = next(
        entry for entry in result.comparisons
        if entry.scenario_name == "neutral"
    )

    assert neutral.pnl_change == pytest.approx(0.0)
