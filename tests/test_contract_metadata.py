"""Regression tests for option contract compatibility metadata."""

import pytest
from pydantic import ValidationError

from app.data.contract_metadata import (
    DeliverableAssetType,
    ExerciseStyle,
    OptionContractMetadata,
    OptionDeliverable,
    SettlementType,
)


def make_deliverable(**overrides):
    values = {
        "symbol": "SPY",
        "asset_type": DeliverableAssetType.EQUITY,
        "units": 100.0,
        "currency": None,
    }

    values.update(overrides)

    return OptionDeliverable(**values)


def make_metadata(**overrides):
    values = {
        "non_standard": False,
        "mini": False,
        "exercise_style": ExerciseStyle.AMERICAN,
        "settlement_type": SettlementType.PHYSICAL,
        "option_root": "SPY",
        "deliverables": (make_deliverable(),),
    }

    values.update(overrides)

    return OptionContractMetadata(**values)


# ============================================================
# Standard contract metadata
# ============================================================


def test_standard_contract_metadata():
    metadata = make_metadata()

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


def test_unknown_metadata_remains_unknown():
    metadata = OptionContractMetadata()

    assert metadata.non_standard is None
    assert metadata.mini is None
    assert metadata.exercise_style is None
    assert metadata.settlement_type is None
    assert metadata.option_root is None
    assert metadata.deliverables is None


def test_partial_metadata_does_not_assume_standard_contract():
    metadata = OptionContractMetadata(
        exercise_style=ExerciseStyle.AMERICAN,
        option_root="SPY",
    )

    assert metadata.non_standard is None
    assert metadata.mini is None
    assert metadata.settlement_type is None
    assert metadata.deliverables is None


def test_adjusted_contract_metadata_is_preserved():
    metadata = make_metadata(
        non_standard=True,
        deliverables=(
            make_deliverable(units=150.0),
        ),
    )

    assert metadata.non_standard is True
    assert metadata.deliverables[0].units == 150.0


def test_mini_contract_metadata_is_preserved():
    metadata = make_metadata(
        mini=True,
        deliverables=(
            make_deliverable(units=10.0),
        ),
    )

    assert metadata.mini is True
    assert metadata.deliverables[0].units == 10.0


def test_european_cash_settled_metadata():
    metadata = make_metadata(
        exercise_style=ExerciseStyle.EUROPEAN,
        settlement_type=SettlementType.CASH,
        option_root="SPX",
        deliverables=None,
    )

    assert metadata.exercise_style == ExerciseStyle.EUROPEAN
    assert metadata.settlement_type == SettlementType.CASH
    assert metadata.option_root == "SPX"
    assert metadata.deliverables is None


# ============================================================
# Deliverable representation
# ============================================================


def test_multiple_deliverable_components():
    equity = make_deliverable(units=50.0)

    cash = make_deliverable(
        symbol="USD",
        asset_type=DeliverableAssetType.CASH,
        units=25.0,
        currency="USD",
    )

    metadata = make_metadata(
        non_standard=True,
        deliverables=(equity, cash),
    )

    assert len(metadata.deliverables) == 2
    assert metadata.deliverables[0] == equity
    assert metadata.deliverables[1] == cash


def test_unknown_and_empty_deliverables_are_distinct():
    unknown = make_metadata(deliverables=None)
    empty = make_metadata(deliverables=())

    assert unknown.deliverables is None
    assert empty.deliverables == ()


def test_deliverable_collection_is_immutable_tuple():
    metadata = make_metadata(
        deliverables=[make_deliverable()],
    )

    assert isinstance(metadata.deliverables, tuple)


def test_other_deliverable_asset_type_is_preserved():
    deliverable = make_deliverable(
        asset_type=DeliverableAssetType.OTHER,
    )

    assert deliverable.asset_type == DeliverableAssetType.OTHER


# ============================================================
# Symbol and currency normalization
# ============================================================


@pytest.mark.parametrize(
    "value",
    ["spy", " SPY ", " spy ", "SpY"],
)
def test_deliverable_symbol_normalization(value):
    deliverable = make_deliverable(symbol=value)

    assert deliverable.symbol == "SPY"


@pytest.mark.parametrize(
    "value",
    ["spy", " SPY ", " spy ", "SpY"],
)
def test_option_root_normalization(value):
    metadata = make_metadata(option_root=value)

    assert metadata.option_root == "SPY"


@pytest.mark.parametrize(
    "value",
    ["usd", " USD ", " UsD "],
)
def test_currency_normalization(value):
    deliverable = make_deliverable(currency=value)

    assert deliverable.currency == "USD"


@pytest.mark.parametrize("value", ["", " ", "\t"])
def test_blank_deliverable_symbol_rejected(value):
    with pytest.raises(ValidationError):
        make_deliverable(symbol=value)


@pytest.mark.parametrize("value", ["", " ", "\t"])
def test_blank_option_root_rejected(value):
    with pytest.raises(ValidationError):
        make_metadata(option_root=value)


@pytest.mark.parametrize("value", ["", " ", "\t"])
def test_blank_currency_rejected(value):
    with pytest.raises(ValidationError):
        make_deliverable(currency=value)


# ============================================================
# Numerical validation
# ============================================================


@pytest.mark.parametrize(
    "value",
    [
        0,
        -1,
        -100.0,
        float("nan"),
        float("inf"),
        float("-inf"),
        "invalid",
        None,
    ],
)
def test_invalid_deliverable_units_rejected(value):
    with pytest.raises(ValidationError):
        make_deliverable(units=value)


@pytest.mark.parametrize(
    "value",
    [0.5, 1, 10.0, 100.0, 150.25],
)
def test_positive_deliverable_units_preserved(value):
    deliverable = make_deliverable(units=value)

    assert deliverable.units == value


# ============================================================
# Strict boolean validation
# ============================================================


@pytest.mark.parametrize("field", ["non_standard", "mini"])
@pytest.mark.parametrize(
    "value",
    [0, 1, "false", "true", "0", "1"],
)
def test_non_boolean_contract_flags_rejected(field, value):
    with pytest.raises(ValidationError):
        make_metadata(**{field: value})


@pytest.mark.parametrize("field", ["non_standard", "mini"])
@pytest.mark.parametrize("value", [True, False, None])
def test_valid_contract_flags_preserved(field, value):
    metadata = make_metadata(**{field: value})

    assert getattr(metadata, field) is value


# ============================================================
# Enum validation
# ============================================================


@pytest.mark.parametrize(
    "value",
    ["A", "E", "unknown", "invalid"],
)
def test_unsupported_exercise_style_rejected(value):
    with pytest.raises(ValidationError):
        make_metadata(exercise_style=value)


@pytest.mark.parametrize(
    "value",
    ["P", "C", "unknown", "invalid"],
)
def test_unsupported_settlement_type_rejected(value):
    with pytest.raises(ValidationError):
        make_metadata(settlement_type=value)


@pytest.mark.parametrize(
    "value",
    ["STOCK", "unknown", "invalid"],
)
def test_unsupported_deliverable_asset_type_rejected(value):
    with pytest.raises(ValidationError):
        make_deliverable(asset_type=value)


def test_normalized_enum_strings_are_accepted():
    metadata = make_metadata(
        exercise_style="american",
        settlement_type="physical",
        deliverables=(
            make_deliverable(asset_type="equity"),
        ),
    )

    assert metadata.exercise_style == ExerciseStyle.AMERICAN
    assert metadata.settlement_type == SettlementType.PHYSICAL

    assert (
        metadata.deliverables[0].asset_type
        == DeliverableAssetType.EQUITY
    )


# ============================================================
# Model boundaries and immutability
# ============================================================


def test_unknown_metadata_field_rejected():
    with pytest.raises(ValidationError):
        make_metadata(unexpected_field=True)


def test_unknown_deliverable_field_rejected():
    with pytest.raises(ValidationError):
        make_deliverable(unexpected_field=True)


def test_contract_metadata_is_frozen():
    metadata = make_metadata()

    with pytest.raises(ValidationError):
        metadata.non_standard = True


def test_deliverable_is_frozen():
    deliverable = make_deliverable()

    with pytest.raises(ValidationError):
        deliverable.units = 150.0


def test_nested_deliverable_is_frozen():
    metadata = make_metadata()

    with pytest.raises(ValidationError):
        metadata.deliverables[0].units = 150.0


# ============================================================
# Serialization and reconstruction
# ============================================================


def test_standard_metadata_json_round_trip():
    original = make_metadata()

    restored = OptionContractMetadata.model_validate_json(
        original.model_dump_json()
    )

    assert restored == original
    assert isinstance(restored.deliverables, tuple)


def test_unknown_metadata_json_round_trip():
    original = OptionContractMetadata()

    restored = OptionContractMetadata.model_validate_json(
        original.model_dump_json()
    )

    assert restored == original
    assert restored.non_standard is None
    assert restored.deliverables is None


def test_multiple_deliverables_json_round_trip():
    original = make_metadata(
        non_standard=True,
        deliverables=(
            make_deliverable(units=50.0),
            make_deliverable(
                symbol="USD",
                asset_type=DeliverableAssetType.CASH,
                units=25.0,
                currency="USD",
            ),
        ),
    )

    restored = OptionContractMetadata.model_validate_json(
        original.model_dump_json()
    )

    assert restored == original
    assert len(restored.deliverables) == 2


def test_serialized_enum_values_are_provider_independent():
    metadata = make_metadata()

    payload = metadata.model_dump(mode="json")

    assert payload["exercise_style"] == "american"
    assert payload["settlement_type"] == "physical"
    assert payload["deliverables"][0]["asset_type"] == "equity"


@pytest.mark.parametrize(
    "value",
    [
        True,
        False,
        "100",
        "100.0",
        "1e2",
        b"100",
    ],
)
def test_coercible_deliverable_units_rejected(value):
    with pytest.raises(ValidationError):
        make_deliverable(units=value)
