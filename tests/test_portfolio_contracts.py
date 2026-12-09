"""Contract-aware portfolio leg regression tests."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from app.analytics.portfolio import OptionLeg
from app.data.options import OptionContract
from app.data.product_policy import ProductPolicyError
from app.expiration_time import resolve_expiration_timing
from tests.support.market_quality import standard_contract_metadata


EXPIRATION = date(2026, 12, 8)

CUTOFF = datetime(
    2026, 12, 8, 21, tzinfo=timezone.utc
)


def make_contract(option_type="call"):
    return OptionContract(
        underlying_symbol="SPY",
        contract_symbol=f"SPY-{option_type}-100",
        option_type=option_type,
        strike=100.0,
        expiration=EXPIRATION,
        multiplier=100,
        metadata=standard_contract_metadata("SPY"),
    )


@pytest.mark.parametrize("option_type", ["call", "put"])
@pytest.mark.parametrize("side", ["long", "short"])
@pytest.mark.parametrize("dte", range(8))
def test_contract_aware_leg_fractional_timing(
    option_type, side, dte
):
    contract = make_contract(option_type)

    evaluated_at = CUTOFF - timedelta(
        days=dte,
        hours=1,
    )

    leg = OptionLeg.from_contract(
        contract,
        side=side,
        quantity=3,
        entry_price=2.5,
    )

    assert leg.contract is contract
    assert leg.side == side
    assert leg.quantity == 3
    assert leg.entry_price == 2.5
    assert leg.multiplier == 100
    assert leg.option_type == option_type

    timing = leg.resolve_timing(
        evaluated_at=evaluated_at
    )

    assert timing == resolve_expiration_timing(
        contract,
        evaluated_at=evaluated_at,
    )

    assert timing.calendar_dte == dte
    assert timing.remaining_seconds == dte * 86400 + 3600
    assert timing.time_to_expiry == (
        timing.remaining_seconds / (365 * 86400)
    )
    assert not timing.expired


@pytest.mark.parametrize(
    "field,value",
    [
        ("underlying_symbol", "QQQ"),
        ("option_type", "put"),
        ("strike", 105.0),
        ("expiration", date(2026, 12, 9)),
        ("multiplier", 10),
    ],
)
def test_contract_identity_mismatch_rejected(field, value):
    leg = OptionLeg.from_contract(
        make_contract(),
        side="long",
        quantity=1,
    )

    with pytest.raises(ValueError, match="contract mismatch"):
        replace(leg, **{field: value})


@pytest.mark.parametrize("offset", [-1, 0, 1])
def test_portfolio_leg_expiration_boundary(offset):
    leg = OptionLeg.from_contract(
        make_contract(),
        side="short",
        quantity=1,
    )

    timing = leg.resolve_timing(
        evaluated_at=CUTOFF + timedelta(seconds=offset)
    )

    assert timing.remaining_seconds == max(0, -offset)
    assert timing.expired == (offset >= 0)


def test_missing_contract_metadata_rejected():
    leg = OptionLeg(
        "SPY",
        "call",
        "long",
        100.0,
        EXPIRATION,
        1,
    )

    with pytest.raises(
        ValueError,
        match="requires normalized contract metadata",
    ):
        leg.resolve_timing(
            evaluated_at=CUTOFF - timedelta(hours=1)
        )


def test_ineligible_contract_rejected_by_timing():
    contract = make_contract().model_copy(
        update={"multiplier": 10}
    )

    leg = OptionLeg.from_contract(
        contract,
        side="long",
        quantity=1,
    )

    with pytest.raises(ProductPolicyError):
        leg.resolve_timing(
            evaluated_at=CUTOFF - timedelta(hours=1)
        )


@pytest.mark.parametrize("contract", [None, {}, "SPY"])
def test_invalid_contract_constructor_rejected(contract):
    with pytest.raises(TypeError, match="OptionContract"):
        OptionLeg.from_contract(
            contract,
            side="long",
            quantity=1,
        )


def test_naive_valuation_timestamp_rejected():
    leg = OptionLeg.from_contract(
        make_contract(),
        side="long",
        quantity=1,
    )

    with pytest.raises(ValueError, match="timezone"):
        leg.resolve_timing(
            evaluated_at=datetime(2026, 12, 8, 15)
        )
