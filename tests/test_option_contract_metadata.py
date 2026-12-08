"""Integration tests for metadata attached to option contracts."""

from datetime import date

import pytest
from pydantic import ValidationError

from app.data.contract_metadata import (
    DeliverableAssetType,
    ExerciseStyle,
    OptionContractMetadata,
    OptionDeliverable,
    SettlementType,
)
from app.data.options import OptionContract


def make_contract(**overrides):
    values = {
        "underlying_symbol": "SPY",
        "contract_symbol": "SPY 270108C00720000",
        "option_type": "call",
        "strike": 720.0,
        "expiration": date(2027, 1, 8),
        "multiplier": 100,
    }

    values.update(overrides)

    return OptionContract(**values)


def make_standard_metadata():
    return OptionContractMetadata(
        non_standard=False,
        mini=False,
        exercise_style=ExerciseStyle.AMERICAN,
        settlement_type=SettlementType.PHYSICAL,
        option_root="SPY",
        deliverables=(
            OptionDeliverable(
                symbol="SPY",
                asset_type=DeliverableAssetType.EQUITY,
                units=100.0,
            ),
        ),
    )


def test_existing_constructor_remains_compatible():
    contract = make_contract()

    assert contract.underlying_symbol == "SPY"
    assert contract.multiplier == 100

    assert isinstance(
        contract.metadata,
        OptionContractMetadata,
    )


def test_default_metadata_does_not_assume_standard_contract():
    metadata = make_contract().metadata

    assert metadata.non_standard is None
    assert metadata.mini is None
    assert metadata.exercise_style is None
    assert metadata.settlement_type is None
    assert metadata.option_root is None
    assert metadata.deliverables is None


def test_default_metadata_instances_are_independent():
    first = make_contract()
    second = make_contract()

    assert first.metadata == second.metadata
    assert first.metadata is not second.metadata


def test_explicit_standard_metadata_is_preserved():
    metadata = make_standard_metadata()

    contract = make_contract(metadata=metadata)

    assert contract.metadata == metadata
    assert contract.metadata.non_standard is False
    assert contract.metadata.deliverables[0].units == 100.0


def test_adjusted_metadata_is_preserved():
    metadata = OptionContractMetadata(
        non_standard=True,
        option_root="SPY1",
        deliverables=(
            OptionDeliverable(
                symbol="SPY",
                asset_type=DeliverableAssetType.EQUITY,
                units=150.0,
            ),
        ),
    )

    contract = make_contract(metadata=metadata)

    assert contract.metadata.non_standard is True
    assert contract.metadata.option_root == "SPY1"
    assert contract.metadata.deliverables[0].units == 150.0


def test_metadata_dictionary_is_validated():
    metadata = make_standard_metadata()

    contract = make_contract(
        metadata=metadata.model_dump(mode="json"),
    )

    assert contract.metadata == metadata


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        "standard",
        100,
        [],
    ],
)
def test_invalid_metadata_rejected(value):
    with pytest.raises(ValidationError):
        make_contract(metadata=value)


def test_invalid_nested_metadata_rejected():
    with pytest.raises(ValidationError):
        make_contract(
            metadata={"non_standard": "false"},
        )


def test_contract_metadata_cannot_be_reassigned():
    contract = make_contract()

    with pytest.raises(ValidationError):
        contract.metadata = make_standard_metadata()


def test_nested_contract_metadata_is_immutable():
    contract = make_contract(
        metadata=make_standard_metadata(),
    )

    with pytest.raises(ValidationError):
        contract.metadata.non_standard = True


def test_nested_deliverables_are_immutable():
    contract = make_contract(
        metadata=make_standard_metadata(),
    )

    with pytest.raises(ValidationError):
        contract.metadata.deliverables[0].units = 150.0


def test_standard_contract_json_round_trip():
    original = make_contract(
        metadata=make_standard_metadata(),
    )

    restored = OptionContract.model_validate_json(
        original.model_dump_json(),
    )

    assert restored == original
    assert restored.metadata == original.metadata


def test_unknown_metadata_json_round_trip():
    original = make_contract()

    restored = OptionContract.model_validate_json(
        original.model_dump_json(),
    )

    assert restored == original
    assert restored.metadata.non_standard is None
    assert restored.metadata.deliverables is None


def test_legacy_contract_payload_without_metadata():
    original = make_contract()

    payload = original.model_dump(mode="json")
    payload.pop("metadata")

    restored = OptionContract.model_validate(payload)

    assert restored == original
    assert restored.metadata.non_standard is None
