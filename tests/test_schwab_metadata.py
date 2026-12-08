"""Regression tests for Schwab metadata normalization."""

from copy import deepcopy

import pytest

from app.data.contract_metadata import (
    DeliverableAssetType,
    ExerciseStyle,
    OptionContractMetadata,
    SettlementType,
)
from app.data.providers.schwab_metadata import (
    normalize_contract_metadata,
)


def make_entry(**overrides):
    """Representative live Schwab SPY contract metadata."""

    entry = {
        "nonStandard": False,
        "mini": False,
        "exerciseType": "A",
        "settlementType": "P",
        "optionRoot": "SPY",
        "optionDeliverablesList": [
            {
                "symbol": "SPY",
                "assetType": "STOCK",
                "deliverableUnits": 100.0,
                "currencyType": None,
            },
        ],
    }

    entry.update(overrides)

    return entry


def test_live_standard_contract_metadata():
    metadata = normalize_contract_metadata(
        make_entry()
    )

    assert metadata.non_standard is False
    assert metadata.mini is False

    assert metadata.exercise_style == ExerciseStyle.AMERICAN
    assert metadata.settlement_type == SettlementType.PHYSICAL

    assert metadata.option_root == "SPY"

    assert len(metadata.deliverables) == 1

    deliverable = metadata.deliverables[0]

    assert deliverable.symbol == "SPY"
    assert deliverable.asset_type == DeliverableAssetType.EQUITY
    assert deliverable.units == 100.0
    assert deliverable.currency is None


def test_missing_metadata_remains_unknown():
    metadata = normalize_contract_metadata({})

    assert metadata == OptionContractMetadata()


def test_adjusted_contract_preserved():
    metadata = normalize_contract_metadata(
        make_entry(
            nonStandard=True,
            optionRoot="SPY1",
        )
    )

    assert metadata.non_standard is True
    assert metadata.option_root == "SPY1"


def test_mini_contract_preserved():
    metadata = normalize_contract_metadata(
        make_entry(mini=True)
    )

    assert metadata.mini is True


def test_european_cash_settled_contract():
    metadata = normalize_contract_metadata(
        make_entry(
            exerciseType="E",
            settlementType="C",
        )
    )

    assert metadata.exercise_style == ExerciseStyle.EUROPEAN
    assert metadata.settlement_type == SettlementType.CASH


@pytest.mark.parametrize(
    "raw_field, normalized_field",
    [
        ("nonStandard", "non_standard"),
        ("mini", "mini"),
    ],
)
@pytest.mark.parametrize(
    "value",
    [0, 1, "false", "true", [], {}, None],
)
def test_invalid_boolean_remains_unknown(
    raw_field,
    normalized_field,
    value,
):
    metadata = normalize_contract_metadata(
        make_entry(**{raw_field: value})
    )

    assert getattr(metadata, normalized_field) is None


@pytest.mark.parametrize(
    "raw_field, normalized_field",
    [
        ("exerciseType", "exercise_style"),
        ("settlementType", "settlement_type"),
    ],
)
@pytest.mark.parametrize(
    "value",
    ["UNKNOWN", "", " ", 1, [], {}, None],
)
def test_unsupported_enum_remains_unknown(
    raw_field,
    normalized_field,
    value,
):
    metadata = normalize_contract_metadata(
        make_entry(**{raw_field: value})
    )

    assert getattr(metadata, normalized_field) is None


@pytest.mark.parametrize(
    "value",
    ["spy", " SPY ", " spy "],
)
def test_option_root_normalization(value):
    metadata = normalize_contract_metadata(
        make_entry(optionRoot=value)
    )

    assert metadata.option_root == "SPY"


@pytest.mark.parametrize(
    "value",
    ["", " ", 100, [], {}, None],
)
def test_invalid_option_root_remains_unknown(value):
    metadata = normalize_contract_metadata(
        make_entry(optionRoot=value)
    )

    assert metadata.option_root is None


def test_multiple_deliverables_preserved():
    entry = make_entry(nonStandard=True)

    entry["optionDeliverablesList"].append(
        {
            "symbol": "USD",
            "assetType": "CASH",
            "deliverableUnits": 25.0,
            "currencyType": "USD",
        }
    )

    metadata = normalize_contract_metadata(entry)

    assert len(metadata.deliverables) == 2

    assert (
        metadata.deliverables[0].asset_type
        == DeliverableAssetType.EQUITY
    )

    assert (
        metadata.deliverables[1].asset_type
        == DeliverableAssetType.CASH
    )

    assert metadata.deliverables[1].units == 25.0
    assert metadata.deliverables[1].currency == "USD"


def test_unknown_asset_type_preserved_as_other():
    entry = make_entry()

    entry["optionDeliverablesList"][0][
        "assetType"
    ] = "UNKNOWN_ASSET"

    metadata = normalize_contract_metadata(entry)

    assert (
        metadata.deliverables[0].asset_type
        == DeliverableAssetType.OTHER
    )


def test_empty_deliverables_remain_empty():
    metadata = normalize_contract_metadata(
        make_entry(optionDeliverablesList=[])
    )

    assert metadata.deliverables == ()


@pytest.mark.parametrize(
    "value",
    [None, {}, "100 SPY", 100, True],
)
def test_invalid_deliverable_collection_remains_unknown(
    value,
):
    metadata = normalize_contract_metadata(
        make_entry(optionDeliverablesList=value)
    )

    assert metadata.deliverables is None


@pytest.mark.parametrize(
    "value",
    [
        True,
        False,
        0,
        -1,
        "100",
        None,
        float("nan"),
        float("inf"),
        float("-inf"),
        10**400,
    ],
)
def test_invalid_deliverable_units_remain_unknown(value):
    entry = make_entry()

    entry["optionDeliverablesList"][0][
        "deliverableUnits"
    ] = value

    metadata = normalize_contract_metadata(entry)

    assert metadata.deliverables is None


@pytest.mark.parametrize(
    "field",
    ["symbol", "assetType", "deliverableUnits"],
)
def test_missing_deliverable_field_remains_unknown(field):
    entry = make_entry()

    entry["optionDeliverablesList"][0].pop(field)

    metadata = normalize_contract_metadata(entry)

    assert metadata.deliverables is None


@pytest.mark.parametrize(
    "value",
    ["", " ", 100, True, [], {}],
)
def test_invalid_currency_remains_unknown(value):
    entry = make_entry()

    entry["optionDeliverablesList"][0][
        "currencyType"
    ] = value

    metadata = normalize_contract_metadata(entry)

    assert metadata.deliverables is None


@pytest.mark.parametrize(
    "invalid_component",
    [
        None,
        {},
        "cash",
        100,
        {
            "symbol": "USD",
            "assetType": "CASH",
            "deliverableUnits": -25,
        },
    ],
)
def test_invalid_component_invalidates_entire_collection(
    invalid_component,
):
    entry = make_entry(nonStandard=True)

    entry["optionDeliverablesList"].append(
        invalid_component
    )

    metadata = normalize_contract_metadata(entry)

    assert metadata.deliverables is None


def test_symbol_and_currency_normalization():
    entry = make_entry()

    entry["optionDeliverablesList"][0].update(
        {
            "symbol": " spy ",
            "assetType": " stock ",
            "currencyType": " usd ",
        }
    )

    metadata = normalize_contract_metadata(entry)

    assert metadata.deliverables[0].symbol == "SPY"
    assert metadata.deliverables[0].currency == "USD"

    assert (
        metadata.deliverables[0].asset_type
        == DeliverableAssetType.EQUITY
    )


def test_input_payload_is_not_modified():
    entry = make_entry()
    original = deepcopy(entry)

    normalize_contract_metadata(entry)

    assert entry == original


@pytest.mark.parametrize(
    "value",
    [None, [], "invalid", 100, True],
)
def test_invalid_top_level_entry_rejected(value):
    with pytest.raises(ValueError):
        normalize_contract_metadata(value)
