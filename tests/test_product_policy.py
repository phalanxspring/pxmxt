"""Regression tests for the explicit analytical product registry."""
from dataclasses import FrozenInstanceError
from datetime import date, time

import pytest

from app.data.contract_metadata import (
    DeliverableAssetType, ExerciseStyle, OptionContractMetadata,
    OptionDeliverable, SettlementType,
)
from app.data.options import OptionContract
from app.data.product_policy import (
    PRODUCT_POLICIES, ProductPolicyError, ProductType,
    get_product_policy, resolve_product_policy,
)


def make_contract(symbol="SPY", **overrides):
    values = dict(
        underlying_symbol=symbol,
        contract_symbol=f"{symbol:<6}270108C00719000",
        option_type="call", strike=719.0,
        expiration=date(2027, 1, 8), multiplier=100,
        metadata=OptionContractMetadata(
            non_standard=False, mini=False,
            exercise_style=ExerciseStyle.AMERICAN,
            settlement_type=SettlementType.PHYSICAL,
            option_root=symbol,
            deliverables=(OptionDeliverable(
                symbol=symbol, asset_type=DeliverableAssetType.EQUITY,
                units=100.0,
            ),),
        ),
    )
    values.update(overrides)
    return OptionContract(**values)


@pytest.mark.parametrize("symbol,kind", [
    ("SPY", ProductType.ETF), ("QQQ", ProductType.ETF),
    ("IWM", ProductType.ETF), ("AAPL", ProductType.EQUITY),
    ("MSFT", ProductType.EQUITY),
])
def test_supported_products(symbol, kind):
    policy = get_product_policy(symbol)
    assert policy.symbol == symbol
    assert policy.product_type is kind
    assert policy.regular_model_open == time(9, 30)
    assert policy.regular_model_cutoff == time(16)
    assert policy.extended_hours_supported is False
    assert resolve_product_policy(make_contract(symbol)) is policy


@pytest.mark.parametrize("symbol", [" spy ", "spy", "SpY"])
def test_normalized_lookup(symbol):
    assert get_product_policy(symbol) is get_product_policy("SPY")


@pytest.mark.parametrize("symbol", ["", " ", "NVDA", "SPX", "SPY1"])
def test_unknown_product_rejected(symbol):
    with pytest.raises(ProductPolicyError, match="Unsupported product"):
        get_product_policy(symbol)


@pytest.mark.parametrize("value", [None, 1, True, [], {}])
def test_invalid_symbol_type(value):
    with pytest.raises(TypeError):
        get_product_policy(value)


def test_compatible_unknown_contract_rejected():
    with pytest.raises(ProductPolicyError, match="Unsupported product"):
        resolve_product_policy(make_contract("NVDA"))


@pytest.mark.parametrize("overrides", [
    {"multiplier": 10}, {"metadata": OptionContractMetadata()},
])
def test_incompatible_contract_rejected(overrides):
    with pytest.raises(ProductPolicyError, match="Ineligible contract"):
        resolve_product_policy(make_contract(**overrides))


@pytest.mark.parametrize("value", [None, "SPY", {}])
def test_invalid_contract_type(value):
    with pytest.raises(TypeError, match="OptionContract"):
        resolve_product_policy(value)


def test_policy_immutable():
    with pytest.raises(FrozenInstanceError):
        get_product_policy("SPY").extended_hours_supported = True


def test_registry_immutable():
    with pytest.raises(TypeError):
        PRODUCT_POLICIES["NVDA"] = get_product_policy("SPY")


def test_resolution_does_not_modify_contract():
    contract = make_contract()
    before = contract.model_dump()
    assert resolve_product_policy(contract) == resolve_product_policy(contract)
    assert contract.model_dump() == before
