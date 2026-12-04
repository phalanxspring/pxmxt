
from datetime import date, timedelta

import pytest

from app.analytics.portfolio import (
    OptionLeg,
    OpenPosition,
    Portfolio,
)
from app.analytics.risk import (
    assess_position_risk,
    assess_portfolio_risk,
)


@pytest.fixture
def expiration():
    return date.today() + timedelta(days=30)


def make_leg(
    expiration,
    *,
    option_type,
    side,
    strike,
    entry_price,
    quantity=1,
    multiplier=100,
):
    return OptionLeg(
        underlying_symbol="SPY",
        option_type=option_type,
        side=side,
        strike=strike,
        expiration=expiration,
        quantity=quantity,
        multiplier=multiplier,
        entry_price=entry_price,
    )


def make_position(position_id, strategy, legs):
    return OpenPosition(
        position_id=position_id,
        strategy=strategy,
        legs=tuple(legs),
    )


def test_long_call_maximum_loss(expiration):
    position = make_position(
        "P001",
        "long_call",
        [
            make_leg(
                expiration,
                option_type="call",
                side="long",
                strike=500,
                entry_price=5.00,
                quantity=2,
            )
        ],
    )

    risk = assess_position_risk(position)

    assert risk.risk_status == "defined"
    assert risk.max_loss == 1000.0
    assert risk.capital_at_risk == 1000.0
    assert risk.buying_power_requirement == 1000.0


def test_long_put_maximum_loss(expiration):
    position = make_position(
        "P002",
        "long_put",
        [
            make_leg(
                expiration,
                option_type="put",
                side="long",
                strike=500,
                entry_price=4.00,
                quantity=3,
            )
        ],
    )

    risk = assess_position_risk(position)

    assert risk.max_loss == 1200.0
    assert risk.capital_at_risk == 1200.0
    assert risk.buying_power_requirement == 1200.0


def test_short_put_maximum_loss_and_buying_power(expiration):
    position = make_position(
        "P003",
        "short_put",
        [
            make_leg(
                expiration,
                option_type="put",
                side="short",
                strike=500,
                entry_price=5.00,
                quantity=2,
            )
        ],
    )

    risk = assess_position_risk(position)

    assert risk.risk_status == "defined"
    assert risk.max_loss == 99000.0
    assert risk.capital_at_risk == 99000.0
    assert risk.buying_power_requirement == 100000.0


def test_short_call_has_unlimited_risk(expiration):
    position = make_position(
        "P004",
        "short_call",
        [
            make_leg(
                expiration,
                option_type="call",
                side="short",
                strike=500,
                entry_price=5.00,
            )
        ],
    )

    risk = assess_position_risk(position)

    assert risk.risk_status == "unlimited"
    assert risk.max_loss is None
    assert risk.capital_at_risk is None
    assert risk.buying_power_requirement is None


@pytest.mark.parametrize(
    "strategy,long_strike,short_strike,long_price,short_price,expected_loss",
    [
        ("bull_put", 490, 500, 1.00, 3.00, 800.00),
        ("bear_call", 510, 500, 1.00, 3.00, 800.00),
        ("bull_call", 500, 510, 5.00, 2.00, 300.00),
        ("bear_put", 510, 500, 5.00, 2.00, 300.00),
    ],
)
def test_vertical_spread_maximum_loss(
    expiration,
    strategy,
    long_strike,
    short_strike,
    long_price,
    short_price,
    expected_loss,
):
    position = make_position(
        f"SPREAD-{strategy}",
        strategy,
        [
            make_leg(
                expiration,
                option_type="put" if "put" in strategy else "call",
                side="long",
                strike=long_strike,
                entry_price=long_price,
            ),
            make_leg(
                expiration,
                option_type="put" if "put" in strategy else "call",
                side="short",
                strike=short_strike,
                entry_price=short_price,
            ),
        ],
    )

    risk = assess_position_risk(position)

    assert risk.risk_status == "defined"
    assert risk.max_loss == pytest.approx(expected_loss)
    assert risk.capital_at_risk == pytest.approx(expected_loss)
    assert risk.buying_power_requirement == pytest.approx(expected_loss)


def test_vertical_spread_rejects_different_expirations(expiration):
    later_expiration = expiration + timedelta(days=7)

    position = make_position(
        "P010",
        "bull_put",
        [
            make_leg(
                expiration,
                option_type="put",
                side="long",
                strike=490,
                entry_price=1.00,
            ),
            make_leg(
                later_expiration,
                option_type="put",
                side="short",
                strike=500,
                entry_price=3.00,
            ),
        ],
    )

    with pytest.raises(ValueError, match="same expiration"):
        assess_position_risk(position)


def test_vertical_spread_rejects_unequal_quantities(expiration):
    position = make_position(
        "P011",
        "bull_put",
        [
            make_leg(
                expiration,
                option_type="put",
                side="long",
                strike=490,
                entry_price=1.00,
                quantity=1,
            ),
            make_leg(
                expiration,
                option_type="put",
                side="short",
                strike=500,
                entry_price=3.00,
                quantity=2,
            ),
        ],
    )

    with pytest.raises(ValueError, match="Unequal leg quantities"):
        assess_position_risk(position)


def test_vertical_spread_rejects_invalid_strike_order(expiration):
    position = make_position(
        "P012",
        "bull_put",
        [
            make_leg(
                expiration,
                option_type="put",
                side="long",
                strike=510,
                entry_price=1.00,
            ),
            make_leg(
                expiration,
                option_type="put",
                side="short",
                strike=500,
                entry_price=3.00,
            ),
        ],
    )

    with pytest.raises(ValueError):
        assess_position_risk(position)


def test_portfolio_risk_aggregates_defined_positions(expiration):
    long_call = make_position(
        "P013",
        "long_call",
        [
            make_leg(
                expiration,
                option_type="call",
                side="long",
                strike=500,
                entry_price=5.00,
            )
        ],
    )

    bull_put = make_position(
        "P014",
        "bull_put",
        [
            make_leg(
                expiration,
                option_type="put",
                side="long",
                strike=490,
                entry_price=1.00,
            ),
            make_leg(
                expiration,
                option_type="put",
                side="short",
                strike=500,
                entry_price=3.00,
            ),
        ],
    )

    portfolio = Portfolio(
        positions=(long_call, bull_put)
    )

    risk = assess_portfolio_risk(portfolio)

    assert risk.position_count == 2
    assert risk.defined_risk_positions == 2
    assert risk.unlimited_risk_positions == 0
    assert risk.total_max_loss == pytest.approx(1300.00)
    assert risk.total_capital_at_risk == pytest.approx(1300.00)
    assert risk.total_buying_power_requirement == pytest.approx(1300.00)


def test_unlimited_risk_makes_portfolio_totals_unknown(expiration):
    long_call = make_position(
        "P015",
        "long_call",
        [
            make_leg(
                expiration,
                option_type="call",
                side="long",
                strike=500,
                entry_price=5.00,
            )
        ],
    )

    short_call = make_position(
        "P016",
        "short_call",
        [
            make_leg(
                expiration,
                option_type="call",
                side="short",
                strike=510,
                entry_price=2.00,
            )
        ],
    )

    portfolio = Portfolio(
        positions=(long_call, short_call)
    )

    risk = assess_portfolio_risk(portfolio)

    assert risk.position_count == 2
    assert risk.defined_risk_positions == 1
    assert risk.unlimited_risk_positions == 1
    assert risk.total_max_loss is None
    assert risk.total_capital_at_risk is None
    assert risk.total_buying_power_requirement is None


def test_empty_portfolio_has_zero_risk():
    risk = assess_portfolio_risk(Portfolio())

    assert risk.position_count == 0
    assert risk.defined_risk_positions == 0
    assert risk.unlimited_risk_positions == 0
    assert risk.total_max_loss == 0
    assert risk.total_capital_at_risk == 0
    assert risk.total_buying_power_requirement == 0


def test_unsupported_strategy_is_rejected(expiration):
    position = make_position(
        "P017",
        "iron_condor",
        [
            make_leg(
                expiration,
                option_type="put",
                side="long",
                strike=480,
                entry_price=0.50,
            )
        ],
    )

    with pytest.raises(ValueError, match="Unsupported risk strategy"):
        assess_position_risk(position)
