
import pytest

from app.analytics.probability import probability_of_profit


def test_probability_above_breakeven():
    result = probability_of_profit(
        spot=100,
        breakeven=95,
        time_to_expiry=30 / 365,
        volatility=0.25,
        direction="above",
    )

    assert 0.5 < result < 1.0


def test_probability_below_breakeven():
    result = probability_of_profit(
        spot=100,
        breakeven=105,
        time_to_expiry=30 / 365,
        volatility=0.25,
        direction="below",
    )

    assert 0.5 < result < 1.0


def test_probabilities_are_complementary():
    common = {
        "spot": 100,
        "breakeven": 100,
        "time_to_expiry": 30 / 365,
        "volatility": 0.25,
    }

    above = probability_of_profit(**common, direction="above")
    below = probability_of_profit(**common, direction="below")

    assert above + below == pytest.approx(1.0)


@pytest.mark.parametrize(
    "direction",
    ["invalid", "", None],
)
def test_invalid_direction(direction):
    with pytest.raises(ValueError):
        probability_of_profit(
            spot=100,
            breakeven=100,
            time_to_expiry=30 / 365,
            volatility=0.25,
            direction=direction,
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"spot": 0},
        {"breakeven": 0},
        {"time_to_expiry": 0},
        {"volatility": 0},
    ],
)
def test_invalid_numeric_inputs(kwargs):
    parameters = {
        "spot": 100,
        "breakeven": 100,
        "time_to_expiry": 30 / 365,
        "volatility": 0.25,
        "direction": "above",
    }
    parameters.update(kwargs)

    with pytest.raises(ValueError):
        probability_of_profit(**parameters)
