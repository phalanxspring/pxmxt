"""API serialization tests for option contract metadata."""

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
from app.schemas.market_data import OptionContractResponse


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


def test_response_preserves_unknown_metadata():
    contract = make_contract()

    response = OptionContractResponse.model_validate(
        contract,
    )

    assert response.metadata == contract.metadata
    assert response.metadata.non_standard is None
    assert response.metadata.deliverables is None


def test_response_preserves_standard_metadata():
    contract = make_contract(
        metadata=make_standard_metadata(),
    )

    response = OptionContractResponse.model_validate(
        contract,
    )

    assert response.metadata == contract.metadata
    assert response.metadata.non_standard is False
    assert response.metadata.option_root == "SPY"
    assert response.metadata.deliverables[0].units == 100.0


def test_response_preserves_adjusted_metadata():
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

    response = OptionContractResponse.model_validate(
        contract,
    )

    assert response.metadata == metadata
    assert response.metadata.non_standard is True
    assert response.metadata.deliverables[0].units == 150.0


def test_response_matches_domain_serialization():
    contract = make_contract(
        metadata=make_standard_metadata(),
    )

    response = OptionContractResponse.model_validate(
        contract,
    )

    assert response.model_dump() == contract.model_dump()


def test_response_json_contains_normalized_metadata():
    contract = make_contract(
        metadata=make_standard_metadata(),
    )

    response = OptionContractResponse.model_validate(
        contract,
    )

    payload = response.model_dump(mode="json")

    metadata = payload["metadata"]

    assert metadata["non_standard"] is False
    assert metadata["mini"] is False
    assert metadata["exercise_style"] == "american"
    assert metadata["settlement_type"] == "physical"
    assert metadata["option_root"] == "SPY"

    assert metadata["deliverables"] == [
        {
            "symbol": "SPY",
            "asset_type": "equity",
            "units": 100.0,
            "currency": None,
        },
    ]


def test_response_json_round_trip():
    contract = make_contract(
        metadata=make_standard_metadata(),
    )

    original = OptionContractResponse.model_validate(
        contract,
    )

    restored = OptionContractResponse.model_validate_json(
        original.model_dump_json(),
    )

    assert restored == original


def test_legacy_response_without_metadata():
    payload = make_contract().model_dump()
    payload.pop("metadata")

    response = OptionContractResponse.model_validate(
        payload,
    )

    assert response.metadata.non_standard is None
    assert response.metadata.deliverables is None


def test_invalid_response_metadata_rejected():
    payload = make_contract().model_dump()

    payload["metadata"] = {
        "non_standard": "false",
    }

    with pytest.raises(ValidationError):
        OptionContractResponse.model_validate(payload)


def test_response_metadata_is_immutable():
    response = OptionContractResponse.model_validate(
        make_contract(),
    )

    with pytest.raises(ValidationError):
        response.metadata = make_standard_metadata()


def test_nested_response_metadata_is_immutable():
    response = OptionContractResponse.model_validate(
        make_contract(
            metadata=make_standard_metadata(),
        ),
    )

    with pytest.raises(ValidationError):
        response.metadata.deliverables[0].units = 150.0
