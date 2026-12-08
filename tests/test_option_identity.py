"""Tests for deterministic OCC/OSI identity parsing."""

from dataclasses import FrozenInstanceError
from datetime import date
from decimal import Decimal

import pytest

from app.data.option_identity import (
    OptionIdentity,
    OptionIdentityError,
    parse_option_symbol,
)


@pytest.mark.parametrize(
    "symbol, root, expiration, right, strike",
    [
        (
            "SPY   270108C00720000",
            "SPY",
            date(2027, 1, 8),
            "call",
            Decimal("720"),
        ),
        (
            "SPY   270108P00720000",
            "SPY",
            date(2027, 1, 8),
            "put",
            Decimal("720"),
        ),
        (
            "AAPL  270115C00250500",
            "AAPL",
            date(2027, 1, 15),
            "call",
            Decimal("250.5"),
        ),
        (
            "QQQ   270115P00500250",
            "QQQ",
            date(2027, 1, 15),
            "put",
            Decimal("500.25"),
        ),
        (
            "SPY1  270108C00720000",
            "SPY1",
            date(2027, 1, 8),
            "call",
            Decimal("720"),
        ),
        (
            "F     270115P00012500",
            "F",
            date(2027, 1, 15),
            "put",
            Decimal("12.5"),
        ),
        (
            "ABCDEF270115C00001000",
            "ABCDEF",
            date(2027, 1, 15),
            "call",
            Decimal("1"),
        ),
        (
            "TEST  280229C00010000",
            "TEST",
            date(2028, 2, 29),
            "call",
            Decimal("10"),
        ),
    ],
)
def test_valid_option_identity(
    symbol,
    root,
    expiration,
    right,
    strike,
):
    identity = parse_option_symbol(symbol)

    assert isinstance(identity, OptionIdentity)
    assert identity.root == root
    assert identity.expiration == expiration
    assert identity.option_type == right
    assert identity.strike == strike

    assert identity.strike_millis == int(
        strike * 1000
    )


@pytest.mark.parametrize(
    "encoded, expected",
    [
        ("00000001", Decimal("0.001")),
        ("00000010", Decimal("0.01")),
        ("00000100", Decimal("0.1")),
        ("00001000", Decimal("1")),
        ("00001234", Decimal("1.234")),
        ("00720000", Decimal("720")),
        ("99999999", Decimal("99999.999")),
    ],
)
def test_exact_strike_decoding(encoded, expected):
    identity = parse_option_symbol(
        f"SPY   270108C{encoded}"
    )

    assert identity.strike == expected
    assert isinstance(identity.strike, Decimal)
    assert isinstance(identity.strike_millis, int)


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        False,
        123,
        1.5,
        [],
        {},
        b"SPY   270108C00720000",
    ],
)
def test_non_string_rejected(value):
    with pytest.raises(OptionIdentityError):
        parse_option_symbol(value)


@pytest.mark.parametrize(
    "value",
    [
        "",
        " ",
        "SPY",
        "SPY270108C00720000",
        "SPY  270108C00720000",
        "SPY    270108C00720000",
        " SPY   270108C00720000",
        "SPY   270108C00720000 ",
        "SPY   270108C00720000\n",
    ],
)
def test_invalid_identifier_length_rejected(value):
    with pytest.raises(OptionIdentityError):
        parse_option_symbol(value)


@pytest.mark.parametrize(
    "value",
    [
        "      270108C00720000",
        " SPY  270108C00720000",
        "SP Y  270108C00720000",
        "spy   270108C00720000",
        "SP-Y  270108C00720000",
        "SPY\t  270108C00720000",
        "SPY   270108X00720000",
        "SPY   270108c00720000",
        "SPY   270108 00720000",
        "SPY   270108C00720A00",
        "SPY   270108C-0720000",
        "SPY   270108C00720.00",
        "SPY   270108C００７２００００",
    ],
)
def test_invalid_identifier_format_rejected(value):
    with pytest.raises(OptionIdentityError):
        parse_option_symbol(value)


@pytest.mark.parametrize(
    "expiration",
    [
        "270000",
        "271301",
        "270101"[:4] + "00",
        "270132",
        "270431",
        "270229",
        "000229"[:2] + "13" + "01",
        "27AA08",
    ],
)
def test_invalid_expiration_rejected(expiration):
    with pytest.raises(OptionIdentityError):
        parse_option_symbol(
            f"SPY   {expiration}C00720000"
        )


def test_zero_strike_rejected():
    with pytest.raises(
        OptionIdentityError,
        match="strike",
    ):
        parse_option_symbol(
            "SPY   270108C00000000"
        )


def test_supported_century_start():
    identity = parse_option_symbol(
        "SPY   000229C00001000"
    )

    assert identity.expiration == date(
        2000, 2, 29
    )


def test_supported_century_end():
    identity = parse_option_symbol(
        "SPY   991231C00001000"
    )

    assert identity.expiration == date(
        2099, 12, 31
    )


def test_identity_is_immutable():
    identity = parse_option_symbol(
        "SPY   270108C00720000"
    )

    with pytest.raises(FrozenInstanceError):
        identity.root = "QQQ"


def test_repeated_parsing_is_deterministic():
    symbol = "SPY   270108C00720000"

    assert (
        parse_option_symbol(symbol)
        == parse_option_symbol(symbol)
    )
