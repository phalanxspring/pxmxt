"""Integration tests for option-chain quality metadata."""

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.data.chain_metadata import OptionChainMetadata
from app.data.options import OptionChain
from app.schemas.market_data import OptionChainResponse


RETRIEVED_AT = datetime(
    2026, 12, 7, 22, 12, 29,
    tzinfo=timezone.utc,
)

QUOTE_TIME = RETRIEVED_AT - timedelta(seconds=5)


def make_metadata(**overrides):
    values = {
        "is_delayed": False,
        "is_truncated": False,
        "underlying_is_delayed": False,
        "underlying_quote_timestamp": QUOTE_TIME,
    }

    values.update(overrides)

    return OptionChainMetadata(**values)


def make_chain(**overrides):
    values = {
        "underlying_symbol": "SPY",
        "underlying_price": 720.83,
        "as_of": RETRIEVED_AT,
        "contracts": [],
    }

    values.update(overrides)

    return OptionChain(**values)


# ============================================================
# Domain model integration
# ============================================================


def test_existing_chain_constructor_remains_compatible():
    chain = make_chain()

    assert chain.underlying_symbol == "SPY"
    assert chain.underlying_price == 720.83
    assert isinstance(chain.metadata, OptionChainMetadata)


def test_default_metadata_remains_unknown():
    metadata = make_chain().metadata

    assert metadata.is_delayed is None
    assert metadata.is_truncated is None
    assert metadata.underlying_is_delayed is None
    assert metadata.underlying_quote_timestamp is None


def test_default_metadata_instances_are_independent():
    first = make_chain()
    second = make_chain()

    assert first.metadata == second.metadata
    assert first.metadata is not second.metadata


def test_explicit_metadata_is_preserved():
    metadata = make_metadata()

    chain = make_chain(metadata=metadata)

    assert chain.metadata == metadata


def test_retrieval_and_quote_timestamps_are_independent():
    chain = make_chain(metadata=make_metadata())

    assert chain.as_of == RETRIEVED_AT

    assert (
        chain.metadata.underlying_quote_timestamp
        == QUOTE_TIME
    )

    assert (
        chain.as_of
        - chain.metadata.underlying_quote_timestamp
    ).total_seconds() == 5


@pytest.mark.parametrize(
    "field",
    [
        "is_delayed",
        "is_truncated",
        "underlying_is_delayed",
    ],
)
def test_adverse_quality_indicators_are_preserved(field):
    metadata = make_metadata(**{field: True})

    chain = make_chain(metadata=metadata)

    assert getattr(chain.metadata, field) is True


def test_stale_underlying_timestamp_is_preserved():
    stale_time = RETRIEVED_AT - timedelta(hours=1)

    chain = make_chain(
        metadata=make_metadata(
            underlying_quote_timestamp=stale_time,
        ),
    )

    assert (
        chain.metadata.underlying_quote_timestamp
        == stale_time
    )


def test_future_underlying_timestamp_is_preserved():
    future_time = RETRIEVED_AT + timedelta(seconds=10)

    chain = make_chain(
        metadata=make_metadata(
            underlying_quote_timestamp=future_time,
        ),
    )

    assert (
        chain.metadata.underlying_quote_timestamp
        == future_time
    )


def test_metadata_dictionary_is_validated():
    metadata = make_metadata()

    chain = make_chain(
        metadata=metadata.model_dump(mode="json"),
    )

    assert chain.metadata == metadata


@pytest.mark.parametrize(
    "value",
    [None, True, "unknown", 100, []],
)
def test_invalid_metadata_rejected(value):
    with pytest.raises(ValidationError):
        make_chain(metadata=value)


def test_invalid_nested_metadata_rejected():
    with pytest.raises(ValidationError):
        make_chain(
            metadata={"is_delayed": "false"},
        )


def test_chain_metadata_cannot_be_reassigned():
    chain = make_chain()

    with pytest.raises(ValidationError):
        chain.metadata = make_metadata()


def test_nested_metadata_is_immutable():
    chain = make_chain(metadata=make_metadata())

    with pytest.raises(ValidationError):
        chain.metadata.is_delayed = True


def test_complete_chain_json_round_trip():
    original = make_chain(metadata=make_metadata())

    restored = OptionChain.model_validate_json(
        original.model_dump_json(),
    )

    assert restored == original


def test_unknown_metadata_json_round_trip():
    original = make_chain()

    restored = OptionChain.model_validate_json(
        original.model_dump_json(),
    )

    assert restored == original


def test_legacy_chain_payload_without_metadata():
    original = make_chain()

    payload = original.model_dump(mode="json")
    payload.pop("metadata")

    restored = OptionChain.model_validate(payload)

    assert restored == original


# ============================================================
# API schema integration
# ============================================================


def make_response(chain):
    return OptionChainResponse.model_validate(
        chain.model_dump(),
    )


def test_response_preserves_unknown_metadata():
    chain = make_chain()
    response = make_response(chain)

    assert response.metadata == chain.metadata


def test_response_preserves_complete_metadata():
    chain = make_chain(metadata=make_metadata())
    response = make_response(chain)

    assert response.metadata == chain.metadata


def test_response_preserves_adverse_metadata():
    chain = make_chain(
        metadata=make_metadata(
            is_delayed=True,
            is_truncated=True,
            underlying_is_delayed=True,
        ),
    )

    response = make_response(chain)

    assert response.metadata.is_delayed is True
    assert response.metadata.is_truncated is True
    assert response.metadata.underlying_is_delayed is True


def test_response_matches_domain_serialization():
    chain = make_chain(metadata=make_metadata())
    response = make_response(chain)

    assert response.model_dump() == chain.model_dump()


def test_response_preserves_timestamp_distinction():
    chain = make_chain(metadata=make_metadata())
    response = make_response(chain)

    assert response.as_of == RETRIEVED_AT

    assert (
        response.metadata.underlying_quote_timestamp
        == QUOTE_TIME
    )


def test_response_json_contains_metadata():
    response = make_response(
        make_chain(metadata=make_metadata()),
    )

    payload = response.model_dump(mode="json")

    assert payload["metadata"] == (
        make_metadata().model_dump(mode="json")
    )


def test_response_json_round_trip():
    original = make_response(
        make_chain(metadata=make_metadata()),
    )

    restored = OptionChainResponse.model_validate_json(
        original.model_dump_json(),
    )

    assert restored == original


def test_legacy_response_without_metadata():
    payload = make_chain().model_dump()
    payload.pop("metadata")

    response = OptionChainResponse.model_validate(
        payload,
    )

    assert response.metadata == OptionChainMetadata()


def test_response_rejects_invalid_metadata():
    payload = make_chain().model_dump()

    payload["metadata"] = {
        "is_truncated": "false",
    }

    with pytest.raises(ValidationError):
        OptionChainResponse.model_validate(payload)


def test_response_metadata_is_immutable():
    response = make_response(make_chain())

    with pytest.raises(ValidationError):
        response.metadata = make_metadata()


def test_nested_response_metadata_is_immutable():
    response = make_response(
        make_chain(metadata=make_metadata()),
    )

    with pytest.raises(ValidationError):
        response.metadata.is_truncated = True
