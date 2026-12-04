
from datetime import date, timedelta

import pytest

from app.analytics.portfolio import (
    OptionLeg,
    OpenPosition,
    Portfolio,
    calculate_portfolio_greeks,
    portfolio_exposure,
)


@pytest.fixture
def expiration():
    return date.today() + timedelta(days=30)


@pytest.fixture
def long_call(expiration):
    return OptionLeg(
        underlying_symbol="AAPL",
        option_type="call",
        side="long",
        strike=200,
        expiration=expiration,
        quantity=1,
        multiplier=100,
        entry_price=5.00,
    )


@pytest.fixture
def market_data(expiration):
    key = f"AAPL|call|200|{expiration.isoformat()}"

    return {
        key: {
            "spot": 200.0,
            "volatility": 0.25,
            "risk_free_rate": 0.04,
            "dividend_yield": 0.0,
        }
    }


def test_option_leg_normalizes_symbol(expiration):
    leg = OptionLeg(
        underlying_symbol=" aapl ",
        option_type="call",
        side="long",
        strike=200,
        expiration=expiration,
        quantity=1,
    )

    assert leg.underlying_symbol == "AAPL"


def test_option_leg_rejects_invalid_quantity(expiration):
    with pytest.raises(ValueError, match="Quantity"):
        OptionLeg(
            underlying_symbol="AAPL",
            option_type="call",
            side="long",
            strike=200,
            expiration=expiration,
            quantity=0,
        )


def test_position_rejects_different_underlyings(expiration):
    legs = (
        OptionLeg(
            underlying_symbol="AAPL",
            option_type="call",
            side="long",
            strike=200,
            expiration=expiration,
            quantity=1,
        ),
        OptionLeg(
            underlying_symbol="MSFT",
            option_type="put",
            side="short",
            strike=400,
            expiration=expiration,
            quantity=1,
        ),
    )

    with pytest.raises(ValueError, match="same underlying"):
        OpenPosition(
            position_id="P001",
            strategy="test",
            legs=legs,
        )


def test_portfolio_rejects_duplicate_position_ids(long_call):
    position = OpenPosition(
        position_id="P001",
        strategy="long_call",
        legs=(long_call,),
    )

    with pytest.raises(ValueError, match="unique"):
        Portfolio(positions=(position, position))


def test_empty_portfolio_greeks_are_zero():
    result = calculate_portfolio_greeks(
        Portfolio(),
        market_data={},
    )

    assert result.delta == 0
    assert result.gamma == 0
    assert result.theta == 0
    assert result.vega == 0
    assert result.rho == 0


def test_long_call_has_positive_delta(long_call, market_data):
    position = OpenPosition(
        position_id="P001",
        strategy="long_call",
        legs=(long_call,),
    )

    result = calculate_portfolio_greeks(
        Portfolio(positions=(position,)),
        market_data=market_data,
    )

    assert result.delta > 0
    assert result.gamma > 0
    assert result.vega > 0


def test_short_call_reverses_greek_signs(long_call, market_data):
    short_call = OptionLeg(
        underlying_symbol="AAPL",
        option_type="call",
        side="short",
        strike=200,
        expiration=long_call.expiration,
        quantity=1,
        multiplier=100,
    )

    position = OpenPosition(
        position_id="P001",
        strategy="short_call",
        legs=(short_call,),
    )

    result = calculate_portfolio_greeks(
        Portfolio(positions=(position,)),
        market_data=market_data,
    )

    assert result.delta < 0
    assert result.gamma < 0
    assert result.vega < 0


def test_contract_multiplier_scales_greeks(
    long_call,
    market_data,
):
    position = OpenPosition(
        position_id="P001",
        strategy="long_call",
        legs=(long_call,),
    )

    doubled_leg = OptionLeg(
        underlying_symbol="AAPL",
        option_type="call",
        side="long",
        strike=200,
        expiration=long_call.expiration,
        quantity=2,
        multiplier=100,
    )

    doubled_position = OpenPosition(
        position_id="P002",
        strategy="long_call",
        legs=(doubled_leg,),
    )

    first = calculate_portfolio_greeks(
        Portfolio(positions=(position,)),
        market_data=market_data,
    )

    second = calculate_portfolio_greeks(
        Portfolio(positions=(doubled_position,)),
        market_data=market_data,
    )

    assert second.delta == pytest.approx(first.delta * 2)
    assert second.gamma == pytest.approx(first.gamma * 2)
    assert second.vega == pytest.approx(first.vega * 2)


def test_missing_market_data_is_rejected(long_call):
    position = OpenPosition(
        position_id="P001",
        strategy="long_call",
        legs=(long_call,),
    )

    with pytest.raises(ValueError, match="Missing market data"):
        calculate_portfolio_greeks(
            Portfolio(positions=(position,)),
            market_data={},
        )


def test_portfolio_exposure_by_underlying(
    long_call,
    expiration,
):
    short_put = OptionLeg(
        underlying_symbol="AAPL",
        option_type="put",
        side="short",
        strike=190,
        expiration=expiration,
        quantity=2,
    )

    other_underlying = OptionLeg(
        underlying_symbol="MSFT",
        option_type="call",
        side="long",
        strike=400,
        expiration=expiration,
        quantity=1,
    )

    portfolio = Portfolio(
        positions=(
            OpenPosition(
                position_id="P001",
                strategy="long_call",
                legs=(long_call,),
            ),
            OpenPosition(
                position_id="P002",
                strategy="short_put",
                legs=(short_put,),
            ),
            OpenPosition(
                position_id="P003",
                strategy="long_call",
                legs=(other_underlying,),
            ),
        )
    )

    exposure = portfolio_exposure(portfolio)

    assert len(exposure) == 2

    aapl = next(
        item for item in exposure
        if item.underlying_symbol == "AAPL"
    )

    assert aapl.position_count == 2
    assert aapl.leg_count == 2
    assert aapl.long_contracts == 1
    assert aapl.short_contracts == 2
