"""Regression tests for underlying price observations."""

from datetime import date, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.data.underlying_price import (
    UnderlyingPriceBasis,
    UnderlyingPriceObservation,
)


NOW = datetime(
    2026, 12, 7, 22, 0, 0,
    tzinfo=timezone.utc,
)


def make_observation(**overrides):
    values = {
        "symbol": "SPY",
        "price": 720.80,
        "observed_at": NOW,
        "basis": UnderlyingPriceBasis.BID_ASK_MIDPOINT,
        "source": "schwab",
        "is_delayed": False,
    }

    values.update(overrides)

    return UnderlyingPriceObservation(**values)


# ============================================================
# Valid observations
# ============================================================


@pytest.mark.parametrize(
    "basis",
    [
        UnderlyingPriceBasis.BID_ASK_MIDPOINT,
        UnderlyingPriceBasis.LAST_TRADE,
    ],
)
def test_supported_price_basis(basis):
    observation = make_observation(basis=basis)

    assert observation.basis == basis
    assert observation.price == 720.80
    assert observation.observed_at == NOW


@pytest.mark.parametrize(
    "basis",
    ["bid_ask_midpoint", "last_trade"],
)
def test_string_price_basis(basis):
    observation = make_observation(basis=basis)

    assert isinstance(
        observation.basis,
        UnderlyingPriceBasis,
    )

    assert observation.basis.value == basis


@pytest.mark.parametrize(
    "price",
    [0.01, 1, 100, 720.80, 1000000.0],
)
def test_positive_finite_price(price):
    observation = make_observation(price=price)

    assert observation.price == price


@pytest.mark.parametrize(
    "symbol, expected",
    [
        ("spy", "SPY"),
        (" SPY ", "SPY"),
        ("qqq", "QQQ"),
        (" aapl ", "AAPL"),
        ("BRK.B", "BRK.B"),
    ],
)
def test_symbol_normalization(symbol, expected):
    observation = make_observation(symbol=symbol)

    assert observation.symbol == expected


@pytest.mark.parametrize(
    "source, expected",
    [
        ("SCHWAB", "schwab"),
        (" Schwab ", "schwab"),
        ("historical", "historical"),
        (" TEST_PROVIDER ", "test_provider"),
    ],
)
def test_source_normalization(source, expected):
    observation = make_observation(source=source)

    assert observation.source == expected


# ============================================================
# Price validation
# ============================================================


@pytest.mark.parametrize(
    "price",
    [
        0,
        -1,
        -720.80,
        float("nan"),
        float("inf"),
        float("-inf"),
        True,
        False,
        "720.80",
        "100",
        "1e2",
        b"720.80",
        None,
        [],
        {},
    ],
)
def test_invalid_price_rejected(price):
    with pytest.raises(ValidationError):
        make_observation(price=price)


# ============================================================
# Symbol and source validation
# ============================================================


@pytest.mark.parametrize(
    "symbol",
    ["", " ", "\t", None, 100, True, [], {}],
)
def test_invalid_symbol_rejected(symbol):
    with pytest.raises(ValidationError):
        make_observation(symbol=symbol)


@pytest.mark.parametrize(
    "source",
    ["", " ", "\t", None, 100, True, [], {}],
)
def test_invalid_source_rejected(source):
    with pytest.raises(ValidationError):
        make_observation(source=source)


# ============================================================
# Price basis validation
# ============================================================


@pytest.mark.parametrize(
    "basis",
    [
        "",
        "unknown",
        "midpoint",
        "mark",
        "underlyingPrice",
        None,
        100,
        True,
        [],
        {},
    ],
)
def test_invalid_price_basis_rejected(basis):
    with pytest.raises(ValidationError):
        make_observation(basis=basis)


# ============================================================
# Delay status
# ============================================================


@pytest.mark.parametrize(
    "value",
    [True, False, None],
)
def test_delay_status_preserved(value):
    observation = make_observation(
        is_delayed=value,
    )

    assert observation.is_delayed is value


def test_missing_delay_status_remains_unknown():
    observation = UnderlyingPriceObservation(
        symbol="SPY",
        price=720.80,
        observed_at=NOW,
        basis=UnderlyingPriceBasis.LAST_TRADE,
        source="schwab",
    )

    assert observation.is_delayed is None


@pytest.mark.parametrize(
    "value",
    [
        0,
        1,
        "true",
        "false",
        "0",
        "1",
        "",
        [],
        {},
    ],
)
def test_invalid_delay_status_rejected(value):
    with pytest.raises(ValidationError):
        make_observation(is_delayed=value)


# ============================================================
# Timestamp normalization
# ============================================================


@pytest.mark.parametrize(
    "offset_hours",
    [-10, -5, 0, 1, 5.5, 9, 14],
)
def test_timezone_normalization(offset_hours):
    offset = timezone(
        timedelta(hours=offset_hours)
    )

    observation = make_observation(
        observed_at=NOW.astimezone(offset),
    )

    assert observation.observed_at == NOW

    assert (
        observation.observed_at.tzinfo
        == timezone.utc
    )


@pytest.mark.parametrize(
    "timestamp",
    [
        "2026-12-07T22:00:00Z",
        "2026-12-07T22:00:00+00:00",
        "2026-12-07T12:00:00-10:00",
        "2026-12-08T07:00:00+09:00",
    ],
)
def test_iso_timestamp_normalization(timestamp):
    observation = make_observation(
        observed_at=timestamp,
    )

    assert observation.observed_at == NOW


def test_microsecond_precision_preserved():
    timestamp = NOW.replace(
        microsecond=123456,
    )

    observation = make_observation(
        observed_at=timestamp,
    )

    assert observation.observed_at == timestamp


@pytest.mark.parametrize(
    "timestamp",
    [
        NOW.replace(tzinfo=None),
        "2026-12-07T22:00:00",
        "2026-12-07",
        date(2026, 12, 7),
        1796680800,
        1796680800000,
        1796680800.0,
        "1796680800",
        "1796680800000",
        "1796680800.0",
        "1.7966808e9",
        True,
        False,
        None,
        "",
        "invalid",
        [],
        {},
    ],
)
def test_invalid_timestamp_rejected(timestamp):
    with pytest.raises(ValidationError):
        make_observation(
            observed_at=timestamp,
        )


# ============================================================
# Observation age is preserved, not silently corrected
# ============================================================


def test_historical_observation_preserved():
    timestamp = NOW - timedelta(days=365)

    observation = make_observation(
        observed_at=timestamp,
    )

    assert observation.observed_at == timestamp


def test_future_observation_preserved():
    timestamp = NOW + timedelta(minutes=5)

    observation = make_observation(
        observed_at=timestamp,
    )

    assert observation.observed_at == timestamp


# ============================================================
# Required fields and model integrity
# ============================================================


@pytest.mark.parametrize(
    "field",
    [
        "symbol",
        "price",
        "observed_at",
        "basis",
        "source",
    ],
)
def test_required_field_missing(field):
    values = make_observation().model_dump()

    del values[field]

    with pytest.raises(ValidationError):
        UnderlyingPriceObservation(**values)


def test_unrecognized_field_rejected():
    with pytest.raises(ValidationError):
        make_observation(unexpected=True)


@pytest.mark.parametrize(
    "field, value",
    [
        ("price", 100.0),
        ("symbol", "QQQ"),
        ("observed_at", NOW),
        ("is_delayed", True),
        ("source", "other"),
    ],
)
def test_observation_is_immutable(field, value):
    observation = make_observation()

    with pytest.raises(ValidationError):
        setattr(observation, field, value)


def test_json_round_trip():
    original = make_observation()

    restored = (
        UnderlyingPriceObservation.model_validate_json(
            original.model_dump_json()
        )
    )

    assert restored == original


def test_dictionary_round_trip():
    original = make_observation()

    restored = (
        UnderlyingPriceObservation.model_validate(
            original.model_dump()
        )
    )

    assert restored == original


def test_json_preserves_unknown_delay():
    original = make_observation(
        is_delayed=None,
    )

    restored = (
        UnderlyingPriceObservation.model_validate_json(
            original.model_dump_json()
        )
    )

    assert restored.is_delayed is None


def test_json_price_basis_is_machine_readable():
    observation = make_observation()

    values = observation.model_dump(
        mode="json",
    )

    assert values["basis"] == "bid_ask_midpoint"


def test_input_dictionary_is_not_modified():
    values = {
        "symbol": " spy ",
        "price": 720.80,
        "observed_at": NOW,
        "basis": "last_trade",
        "source": " SCHWAB ",
    }

    original = values.copy()

    UnderlyingPriceObservation.model_validate(
        values
    )

    assert values == original
