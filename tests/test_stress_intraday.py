"""Permanent intraday stress and expiration diagnostics tests."""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.analytics.portfolio import Portfolio
from app.analytics.pricing import black_scholes
from app.analytics.stress import (
    StressScenario,
    MultiUnderlyingStressScenario,
    UnderlyingStress,
    stress_test_portfolio,
    stress_test_portfolio_multi,
)

from tests.test_portfolio_fractional import (
    make_leg,
    make_book,
    market_data,
)


UTC = timezone.utc
EASTERN = ZoneInfo("America/New_York")

CUTOFF = datetime(2026, 12, 8, 21, tzinfo=UTC)

STRATEGIES = {
    "long_call": (
        ("call", "long", 100.0),
    ),
    "short_call": (
        ("call", "short", 100.0),
    ),
    "long_put": (
        ("put", "long", 100.0),
    ),
    "short_put": (
        ("put", "short", 100.0),
    ),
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


def scenario_for(
    interface,
    *,
    days=0,
    seconds=0,
    price_change=0.0,
    volatility_change=0.0,
):
    if interface == "single":
        return StressScenario(
            name="Intraday regression",
            underlying_change_pct=price_change,
            volatility_change=volatility_change,
            days_forward=days,
            seconds_forward=seconds,
        )

    return MultiUnderlyingStressScenario(
        name="Intraday regression",
        underlying_stresses=(
            UnderlyingStress(
                underlying_symbol="SPY",
                underlying_change_pct=price_change,
                volatility_change=volatility_change,
            ),
        ),
        days_forward=days,
        seconds_forward=seconds,
    )


def engine_for(interface):
    if interface == "single":
        return stress_test_portfolio

    return stress_test_portfolio_multi


def run_stress(
    interface,
    portfolio,
    data,
    *,
    days=0,
    seconds=0,
    price_change=0.0,
    volatility_change=0.0,
    **valuation,
):
    return engine_for(interface)(
        portfolio,
        market_data=data,
        scenario=scenario_for(
            interface,
            days=days,
            seconds=seconds,
            price_change=price_change,
            volatility_change=volatility_change,
        ),
        **valuation,
    )


def strategy_legs(strategy):
    return tuple(
        make_leg(
            option_type=option_type,
            side=side,
            strike=strike,
            quantity=2,
        )
        for option_type, side, strike
        in STRATEGIES[strategy]
    )


@pytest.mark.parametrize("interface", ("single", "multi"))
@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize("offset", (-0.000001, 0, 0.000001))
def test_expiration_boundary_matrix(
    interface,
    strategy,
    dte,
    offset,
):
    legs = strategy_legs(strategy)
    portfolio = make_book(*legs)
    data = market_data(*legs)

    instant = CUTOFF - timedelta(
        days=dte,
        hours=1,
    )

    remaining = (
        CUTOFF - instant
    ).total_seconds()

    result = run_stress(
        interface,
        portfolio,
        data,
        seconds=remaining + offset,
        evaluated_at=instant,
    )

    crossed = offset >= 0
    expected_count = len(legs) if crossed else 0

    assert result.evaluated_at == instant

    assert result.stressed_at == (
        CUTOFF + timedelta(seconds=offset)
    )

    assert result.expiration_crossing_count == expected_count

    position = result.position_results[0]

    assert position.expiration_crossing_count == expected_count
    assert len(position.leg_results) == len(legs)

    expected_current_total = 0.0
    expected_stressed_total = 0.0

    for leg, actual in zip(
        legs,
        position.leg_results,
        strict=True,
    ):
        diagnostic = actual.expiration_diagnostics

        assert diagnostic is not None
        assert diagnostic.evaluated_at == instant
        assert diagnostic.stressed_at == result.stressed_at
        assert diagnostic.valuation_expiry_at == CUTOFF

        assert diagnostic.current_remaining_seconds == remaining

        assert diagnostic.stressed_remaining_seconds == (
            pytest.approx(
                max(0.0, -offset),
                abs=1e-12,
            )
        )

        assert diagnostic.expiration_crossed is crossed
        assert actual.expiration_crossed is crossed

        expected_method = (
            "hypothetical_expiration_payoff"
            if crossed
            else "fractional_black_scholes"
        )

        assert (
            diagnostic.stressed_valuation_method
            == expected_method
        )

        key = (
            f"{leg.underlying_symbol}|"
            f"{leg.option_type}|"
            f"{leg.strike}|"
            f"{leg.expiration.isoformat()}"
        )

        inputs = data[key]

        pricing_inputs = {
            "option_type": leg.option_type,
            "spot": inputs["spot"],
            "strike": leg.strike,
            "volatility": inputs["volatility"],
            "risk_free_rate": inputs["risk_free_rate"],
            "dividend_yield": inputs["dividend_yield"],
        }

        expected_current = black_scholes(
            **pricing_inputs,
            time_to_expiry=remaining / (365 * 86400),
        ).price

        if crossed:
            expected_stressed = (
                max(inputs["spot"] - leg.strike, 0.0)
                if leg.option_type == "call"
                else max(leg.strike - inputs["spot"], 0.0)
            )
        else:
            expected_stressed = black_scholes(
                **pricing_inputs,
                time_to_expiry=(-offset) / (365 * 86400),
            ).price

        assert actual.current_option_price == (
            pytest.approx(expected_current)
        )

        assert actual.stressed_option_price == (
            pytest.approx(expected_stressed)
        )

        direction = 1 if leg.side == "long" else -1

        scale = (
            direction
            * leg.quantity
            * leg.multiplier
        )

        assert actual.current_position_value == (
            pytest.approx(expected_current * scale)
        )

        assert actual.stressed_position_value == (
            pytest.approx(expected_stressed * scale)
        )

        assert actual.pnl_change == pytest.approx(
            (expected_stressed - expected_current) * scale
        )

        expected_current_total += expected_current * scale
        expected_stressed_total += expected_stressed * scale

    assert result.current_value == pytest.approx(
        expected_current_total
    )

    assert result.stressed_value == pytest.approx(
        expected_stressed_total
    )

    assert result.pnl_change == pytest.approx(
        expected_stressed_total - expected_current_total
    )


@pytest.mark.parametrize("interface", ("single", "multi"))
@pytest.mark.parametrize(
    "days,seconds",
    (
        (0, 0),
        (0, 0.000001),
        (0, 0.5),
        (0, 1),
        (0, 60),
        (0, 300),
        (0, 900),
        (0, 1800),
        (0, 3600),
        (1, 0),
        (1, 3600),
        (7, 0),
    ),
)
def test_elapsed_horizon(interface, days, seconds):
    scenario = scenario_for(
        interface,
        days=days,
        seconds=seconds,
    )

    expected = timedelta(
        days=days,
        seconds=seconds,
    )

    assert scenario.horizon == expected

    assert scenario.total_seconds_forward == (
        expected.total_seconds()
    )

    result = run_stress(
        interface,
        Portfolio(),
        {},
        days=days,
        seconds=seconds,
        evaluated_at=CUTOFF,
    )

    assert result.stressed_at == CUTOFF + expected
    assert result.expiration_crossing_count == 0


@pytest.mark.parametrize("interface", ("single", "multi"))
@pytest.mark.parametrize(
    "seconds",
    (
        -1,
        -0.5,
        True,
        False,
        "60",
        None,
        float("nan"),
        float("inf"),
        float("-inf"),
        0.0000001,
        10**400,
    ),
)
def test_invalid_seconds_rejected(interface, seconds):
    with pytest.raises(ValueError):
        scenario_for(interface, seconds=seconds)


@pytest.mark.parametrize("interface", ("single", "multi"))
@pytest.mark.parametrize(
    "days",
    (-1, True, False, 0.5, "1", None, 10**400),
)
def test_invalid_days_rejected(interface, days):
    with pytest.raises(ValueError):
        scenario_for(interface, days=days)


@pytest.mark.parametrize("interface", ("single", "multi"))
def test_legacy_intraday_rejected(interface):
    with pytest.raises(ValueError, match="require evaluated_at"):
        run_stress(
            interface,
            Portfolio(),
            {},
            seconds=60,
            valuation_date=CUTOFF.date(),
        )


@pytest.mark.parametrize("interface", ("single", "multi"))
def test_legacy_diagnostics_unknown(interface):
    leg = make_leg()

    result = run_stress(
        interface,
        make_book(leg),
        market_data(leg),
        valuation_date=CUTOFF.date() - timedelta(days=1),
    )

    position = result.position_results[0]

    assert result.evaluated_at is None
    assert result.stressed_at is None
    assert result.expiration_crossing_count is None
    assert position.expiration_crossing_count is None

    assert (
        position.leg_results[0].expiration_diagnostics
        is None
    )


@pytest.mark.parametrize("interface", ("single", "multi"))
@pytest.mark.parametrize("offset", (0, 0.000001, 60))
def test_expired_current_position_rejected(interface, offset):
    leg = make_leg()

    with pytest.raises(
        ValueError,
        match="requires reconciliation",
    ):
        run_stress(
            interface,
            make_book(leg),
            market_data(leg),
            evaluated_at=(
                CUTOFF + timedelta(seconds=offset)
            ),
        )


@pytest.mark.parametrize("interface", ("single", "multi"))
def test_mixed_expiration_crossing(interface):
    legs = (
        make_leg(
            option_type="call",
            side="long",
            quantity=5,
        ),
        make_leg(
            option_type="put",
            side="short",
            quantity=2,
        ),
        make_leg(
            option_type="call",
            side="short",
            expiration=date(2026, 12, 9),
        ),
        make_leg(
            option_type="put",
            side="long",
            expiration=date(2026, 12, 9),
        ),
    )

    result = run_stress(
        interface,
        make_book(*legs),
        market_data(*legs),
        seconds=3600,
        evaluated_at=CUTOFF - timedelta(hours=1),
    )

    position = result.position_results[0]

    assert result.expiration_crossing_count == 2
    assert position.expiration_crossing_count == 2

    assert tuple(
        leg.expiration_crossed
        for leg in position.leg_results
    ) == (True, True, False, False)


@pytest.mark.parametrize("interface", ("single", "multi"))
def test_early_close_expiration(interface):
    # Thanksgiving Friday: scheduled 1 PM Eastern close.
    expiration = date(2026, 11, 27)

    cutoff = datetime(
        2026, 11, 27, 18,
        tzinfo=UTC,
    )

    leg = make_leg(expiration=expiration)

    result = run_stress(
        interface,
        make_book(leg),
        market_data(leg),
        seconds=1800,
        evaluated_at=cutoff - timedelta(minutes=30),
    )

    diagnostic = (
        result.position_results[0]
        .leg_results[0]
        .expiration_diagnostics
    )

    assert diagnostic.valuation_expiry_at == cutoff
    assert diagnostic.current_remaining_seconds == 1800
    assert diagnostic.stressed_remaining_seconds == 0
    assert diagnostic.expiration_crossed is True


@pytest.mark.parametrize("interface", ("single", "multi"))
@pytest.mark.parametrize(
    "instant,expected_local_hour",
    (
        (
            datetime(2026, 3, 8, 6, 30, tzinfo=UTC),
            3,
        ),
        (
            datetime(2026, 11, 1, 5, 30, tzinfo=UTC),
            1,
        ),
    ),
)
def test_dst_elapsed_time(
    interface,
    instant,
    expected_local_hour,
):
    result = run_stress(
        interface,
        Portfolio(),
        {},
        seconds=3600,
        evaluated_at=instant.astimezone(EASTERN),
    )

    assert result.evaluated_at == instant
    assert result.stressed_at == instant + timedelta(hours=1)

    assert (
        result.stressed_at.astimezone(EASTERN).hour
        == expected_local_hour
    )


@pytest.mark.parametrize("interface", ("single", "multi"))
def test_datetime_overflow_rejected(interface):
    with pytest.raises(ValueError, match="range"):
        run_stress(
            interface,
            Portfolio(),
            {},
            seconds=3600,
            evaluated_at=datetime.max.replace(tzinfo=UTC),
        )


@pytest.mark.parametrize("interface", ("single", "multi"))
def test_legacy_date_overflow_rejected(interface):
    with pytest.raises(ValueError, match="range"):
        run_stress(
            interface,
            Portfolio(),
            {},
            days=1,
            valuation_date=date.max,
        )
