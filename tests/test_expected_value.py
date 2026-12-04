
import pytest

from app.analytics.spreads import analyze_spread
from app.analytics.expected_value import calculate_expected_value


@pytest.mark.parametrize(
    ("strategy", "long_strike", "short_strike", "long_premium", "short_premium"),
    [
        ("bull_put", 95, 100, 0.50, 2.00),
        ("bear_call", 105, 100, 0.50, 2.00),
        ("bull_call", 100, 105, 2.00, 0.50),
        ("bear_put", 105, 100, 2.00, 0.50),
    ],
)
def test_expected_value_returns_valid_result(
    strategy,
    long_strike,
    short_strike,
    long_premium,
    short_premium,
):
    analysis = analyze_spread(
        strategy,
        long_strike,
        short_strike,
        long_premium,
        short_premium,
    )

    result = calculate_expected_value(
        analysis,
        spot=100,
        time_to_expiry=30 / 365,
        volatility=0.25,
    )

    assert isinstance(result.expected_gross_pnl, float)
    assert isinstance(result.expected_net_pnl, float)
    assert isinstance(result.expected_return_on_risk, float)
    assert result.commission_cost == 0.0


def test_commissions_are_deducted_from_expected_value():
    analysis = analyze_spread(
        "bull_put",
        95,
        100,
        0.50,
        2.00,
        quantity=2,
    )

    result = calculate_expected_value(
        analysis,
        spot=100,
        time_to_expiry=30 / 365,
        volatility=0.25,
        commission_per_contract_per_leg=0.65,
    )

    assert result.commission_cost == pytest.approx(2.60)

    assert result.expected_net_pnl == pytest.approx(
        result.expected_gross_pnl - 2.60
    )


def test_expected_value_scales_with_quantity():
    single = analyze_spread(
        "bull_put",
        95,
        100,
        0.50,
        2.00,
        quantity=1,
    )

    double = analyze_spread(
        "bull_put",
        95,
        100,
        0.50,
        2.00,
        quantity=2,
    )

    single_result = calculate_expected_value(
        single,
        spot=100,
        time_to_expiry=30 / 365,
        volatility=0.25,
    )

    double_result = calculate_expected_value(
        double,
        spot=100,
        time_to_expiry=30 / 365,
        volatility=0.25,
    )

    assert double_result.expected_gross_pnl == pytest.approx(
        single_result.expected_gross_pnl * 2
    )


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"spot": 0}, "Spot price must be positive."),
        ({"time_to_expiry": 0}, "Time to expiration must be positive."),
        ({"volatility": 0}, "Volatility must be positive."),
        (
            {"commission_per_contract_per_leg": -1},
            "Commission cannot be negative.",
        ),
    ],
)
def test_expected_value_rejects_invalid_inputs(overrides, message):
    analysis = analyze_spread(
        "bull_put",
        95,
        100,
        0.50,
        2.00,
    )

    parameters = {
        "spot": 100,
        "time_to_expiry": 30 / 365,
        "volatility": 0.25,
    }

    parameters.update(overrides)

    with pytest.raises(ValueError, match=message):
        calculate_expected_value(analysis, **parameters)


def test_expected_value_rejects_non_finite_inputs():
    analysis = analyze_spread(
        "bull_put",
        95,
        100,
        0.50,
        2.00,
    )

    with pytest.raises(ValueError, match="finite"):
        calculate_expected_value(
            analysis,
            spot=float("nan"),
            time_to_expiry=30 / 365,
            volatility=0.25,
        )
