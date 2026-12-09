"""Fractional portfolio valuation regression tests."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

from app.analytics import portfolio as module
from app.analytics.portfolio import (
    OptionLeg,
    OpenPosition,
    Portfolio,
    calculate_portfolio_greeks,
)
from app.analytics.pricing import black_scholes
from app.data.options import OptionContract
from app.data.product_policy import ProductPolicyError
from app.market_calendar import MarketCalendarError
from tests.support.market_quality import standard_contract_metadata


EXPIRATION = date(2026, 12, 8)
CUTOFF = datetime(2026, 12, 8, 21, tzinfo=timezone.utc)

METRICS = ("delta", "gamma", "theta", "vega", "rho")

MARKET = {
    "spot": 100.0,
    "volatility": 0.25,
    "risk_free_rate": 0.04,
    "dividend_yield": 0.01,
}


def make_leg(
    option_type="call",
    side="long",
    quantity=1,
    strike=100.0,
    expiration=EXPIRATION,
):
    contract = OptionContract(
        underlying_symbol="SPY",
        contract_symbol=f"SPY-{option_type}-{strike}-{expiration}",
        option_type=option_type,
        strike=strike,
        expiration=expiration,
        multiplier=100,
        metadata=standard_contract_metadata("SPY"),
    )

    return OptionLeg.from_contract(
        contract,
        side=side,
        quantity=quantity,
        entry_price=2.0,
    )


def make_book(*legs):
    return Portfolio(
        positions=(
            OpenPosition(
                position_id="P1",
                strategy="test",
                legs=legs,
            ),
        ),
    )


def market_data(*legs):
    return {
        (
            f"{leg.underlying_symbol}|"
            f"{leg.option_type}|"
            f"{leg.strike}|"
            f"{leg.expiration.isoformat()}"
        ): dict(MARKET)
        for leg in legs
    }


@pytest.mark.parametrize("option_type", ["call", "put"])
@pytest.mark.parametrize("side", ["long", "short"])
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize("quantity", [1, 3])
def test_fractional_greeks_numerical_parity(
    option_type, side, dte, quantity
):
    leg = make_leg(option_type, side, quantity)

    now = CUTOFF - timedelta(days=dte, hours=1)

    expected_time = (
        dte * 86400 + 3600
    ) / (365 * 86400)

    expected = black_scholes(
        option_type=option_type,
        strike=leg.strike,
        time_to_expiry=expected_time,
        **MARKET,
    )

    with patch.object(
        module,
        "black_scholes",
        wraps=black_scholes,
    ) as pricing:
        result = calculate_portfolio_greeks(
            make_book(leg),
            market_data=market_data(leg),
            evaluated_at=now,
        )

    pricing.assert_called_once()

    assert (
        pricing.call_args.kwargs["time_to_expiry"]
        == expected_time
    )

    direction = 1 if side == "long" else -1

    for metric in METRICS:
        assert getattr(result, metric) == pytest.approx(
            getattr(expected, metric)
            * direction
            * quantity
            * 100
        )


@pytest.mark.parametrize("option_type", ["call", "put"])
@pytest.mark.parametrize("side", ["long", "short"])
@pytest.mark.parametrize("seconds", [3600, 300, 60, 1, 0.000001])
def test_same_day_near_expiration(
    option_type, side, seconds
):
    leg = make_leg(option_type, side)

    now = CUTOFF - timedelta(seconds=seconds)

    with patch.object(
        module,
        "black_scholes",
        wraps=black_scholes,
    ) as pricing:
        calculate_portfolio_greeks(
            make_book(leg),
            market_data=market_data(leg),
            evaluated_at=now,
        )

    assert pricing.call_args.kwargs["time_to_expiry"] == (
        seconds / (365 * 86400)
    )


@pytest.mark.parametrize("option_type", ["call", "put"])
@pytest.mark.parametrize("side", ["long", "short"])
@pytest.mark.parametrize("seconds", [0, 1, 3600])
def test_expired_contract_never_reaches_pricing(
    option_type, side, seconds
):
    leg = make_leg(option_type, side)

    with patch.object(module, "black_scholes") as pricing:
        with pytest.raises(ValueError, match="model expiration"):
            calculate_portfolio_greeks(
                make_book(leg),
                market_data=market_data(leg),
                evaluated_at=CUTOFF + timedelta(seconds=seconds),
            )

    pricing.assert_not_called()


@pytest.mark.parametrize("option_type", ["call", "put"])
def test_long_short_greeks_cancel(option_type):
    long = make_leg(option_type, "long", 2)
    short = make_leg(option_type, "short", 2)

    result = calculate_portfolio_greeks(
        make_book(long, short),
        market_data=market_data(long, short),
        evaluated_at=CUTOFF - timedelta(minutes=5),
    )

    for metric in METRICS:
        assert getattr(result, metric) == pytest.approx(0)


@pytest.mark.parametrize(
    "option_type,long_strike,short_strike",
    [
        ("call", 95.0, 100.0),
        ("call", 105.0, 100.0),
        ("put", 95.0, 100.0),
        ("put", 105.0, 100.0),
    ],
)
def test_vertical_spread_fractional_aggregation(
    option_type, long_strike, short_strike
):
    long = make_leg(option_type, "long", 2, long_strike)
    short = make_leg(option_type, "short", 2, short_strike)

    now = CUTOFF - timedelta(minutes=30)
    time = 1800 / (365 * 86400)

    result = calculate_portfolio_greeks(
        make_book(long, short),
        market_data=market_data(long, short),
        evaluated_at=now,
    )

    long_greeks = black_scholes(
        option_type=option_type,
        strike=long_strike,
        time_to_expiry=time,
        **MARKET,
    )

    short_greeks = black_scholes(
        option_type=option_type,
        strike=short_strike,
        time_to_expiry=time,
        **MARKET,
    )

    for metric in METRICS:
        assert getattr(result, metric) == pytest.approx(
            (
                getattr(long_greeks, metric)
                - getattr(short_greeks, metric)
            ) * 200
        )


@pytest.mark.parametrize(
    "zone",
    ["UTC", "Pacific/Honolulu", "America/New_York"],
)
def test_timezone_invariance(zone):
    leg = make_leg()
    now = CUTOFF - timedelta(minutes=10)

    expected = calculate_portfolio_greeks(
        make_book(leg),
        market_data=market_data(leg),
        evaluated_at=now,
    )

    actual = calculate_portfolio_greeks(
        make_book(leg),
        market_data=market_data(leg),
        evaluated_at=now.astimezone(ZoneInfo(zone)),
    )

    assert actual == expected


def test_missing_contract_metadata_fails_closed():
    leg = replace(make_leg(), contract=None)

    with patch.object(module, "black_scholes") as pricing:
        with pytest.raises(ValueError, match="contract metadata"):
            calculate_portfolio_greeks(
                make_book(leg),
                market_data=market_data(leg),
                evaluated_at=CUTOFF - timedelta(hours=1),
            )

    pricing.assert_not_called()


def test_unsupported_contract_fails_closed():
    original = make_leg()

    contract = original.contract.model_copy(
        update={"multiplier": 10}
    )

    leg = OptionLeg.from_contract(
        contract,
        side="long",
        quantity=1,
    )

    with patch.object(module, "black_scholes") as pricing:
        with pytest.raises(ProductPolicyError):
            calculate_portfolio_greeks(
                make_book(leg),
                market_data=market_data(leg),
                evaluated_at=CUTOFF - timedelta(hours=1),
            )

    pricing.assert_not_called()


def test_naive_timestamp_rejected():
    with pytest.raises(ValueError, match="timezone"):
        calculate_portfolio_greeks(
            Portfolio(),
            market_data={},
            evaluated_at=datetime(2026, 12, 8, 15),
        )


def test_conflicting_valuation_inputs_rejected():
    with pytest.raises(ValueError, match="mutually exclusive"):
        calculate_portfolio_greeks(
            Portfolio(),
            market_data={},
            valuation_date=EXPIRATION,
            evaluated_at=CUTOFF,
        )


def test_empty_fractional_portfolio():
    result = calculate_portfolio_greeks(
        Portfolio(),
        market_data={},
        evaluated_at=CUTOFF,
    )

    for metric in METRICS:
        assert getattr(result, metric) == 0


def test_calendar_failure_propagates():
    leg = make_leg()

    with patch(
        "app.expiration_time.get_market_session",
        side_effect=MarketCalendarError("calendar unavailable"),
    ):
        with patch.object(module, "black_scholes") as pricing:
            with pytest.raises(MarketCalendarError):
                calculate_portfolio_greeks(
                    make_book(leg),
                    market_data=market_data(leg),
                    evaluated_at=CUTOFF - timedelta(hours=1),
                )

    pricing.assert_not_called()


def test_early_close_fractional_valuation():
    leg = make_leg(expiration=date(2026, 11, 27))

    now = datetime(
        2026, 11, 27, 17, 30,
        tzinfo=timezone.utc,
    )

    with patch.object(
        module,
        "black_scholes",
        wraps=black_scholes,
    ) as pricing:
        calculate_portfolio_greeks(
            make_book(leg),
            market_data=market_data(leg),
            evaluated_at=now,
        )

    assert pricing.call_args.kwargs["time_to_expiry"] == (
        1800 / (365 * 86400)
    )


@pytest.mark.parametrize("days", [14, 30, 60, 365])
def test_longer_duration_fractional_valuation(days):
    leg = make_leg()
    now = CUTOFF - timedelta(days=days, hours=1)

    with patch.object(
        module,
        "black_scholes",
        wraps=black_scholes,
    ) as pricing:
        calculate_portfolio_greeks(
            make_book(leg),
            market_data=market_data(leg),
            evaluated_at=now,
        )

    assert pricing.call_args.kwargs["time_to_expiry"] == (
        (days * 86400 + 3600) / (365 * 86400)
    )
