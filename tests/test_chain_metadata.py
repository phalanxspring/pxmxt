"""Regression tests for option-chain quality metadata."""

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.data.chain_metadata import OptionChainMetadata


QUOTE_TIME = datetime(
    2026, 12, 7, 22, 10, 49,
    tzinfo=timezone.utc,
)


def make_metadata(**overrides):
    values = {
        "is_delayed": False,
        "is_truncated": False,
        "underlying_is_delayed": False,
        "underlying_quote_timestamp": QUOTE_TIME,
    }

    values.update(overrides)

    return OptionChainMetadata(**values)


# ============================================================
# Known and unknown metadata
# ============================================================


def test_complete_chain_metadata():
    metadata = make_metadata()

    assert metadata.is_delayed is False
    assert metadata.is_truncated is False
    assert metadata.underlying_is_delayed is False

    assert metadata.underlying_quote_timestamp == QUOTE_TIME


def test_unknown_chain_metadata():
    metadata = OptionChainMetadata()

    assert metadata.is_delayed is None
    assert metadata.is_truncated is None
    assert metadata.underlying_is_delayed is None
    assert metadata.underlying_quote_timestamp is None


def test_partial_chain_metadata():
    metadata = OptionChainMetadata(
        is_delayed=False,
    )

    assert metadata.is_delayed is False
    assert metadata.is_truncated is None
    assert metadata.underlying_is_delayed is None
    assert metadata.underlying_quote_timestamp is None


def test_delayed_chain_status_preserved():
    metadata = make_metadata(is_delayed=True)

    assert metadata.is_delayed is True


def test_truncated_chain_status_preserved():
    metadata = make_metadata(is_truncated=True)

    assert metadata.is_truncated is True


def test_delayed_underlying_status_preserved():
    metadata = make_metadata(
        underlying_is_delayed=True,
    )

    assert metadata.underlying_is_delayed is True


def test_independent_delay_indicators():
    metadata = make_metadata(
        is_delayed=False,
        underlying_is_delayed=True,
    )

    assert metadata.is_delayed is False
    assert metadata.underlying_is_delayed is True


# ============================================================
# Strict boolean validation
# ============================================================


@pytest.mark.parametrize(
    "field",
    [
        "is_delayed",
        "is_truncated",
        "underlying_is_delayed",
    ],
)
@pytest.mark.parametrize(
    "value",
    [0, 1, "false", "true", "0", "1"],
)
def test_non_boolean_flags_rejected(field, value):
    with pytest.raises(ValidationError):
        make_metadata(**{field: value})


@pytest.mark.parametrize(
    "field",
    [
        "is_delayed",
        "is_truncated",
        "underlying_is_delayed",
    ],
)
@pytest.mark.parametrize(
    "value",
    [True, False, None],
)
def test_valid_flags_preserved(field, value):
    metadata = make_metadata(**{field: value})

    assert getattr(metadata, field) is value


# ============================================================
# Timestamp validation
# ============================================================


def test_utc_timestamp_preserved():
    metadata = make_metadata()

    assert metadata.underlying_quote_timestamp == QUOTE_TIME

    assert (
        metadata.underlying_quote_timestamp.tzinfo
        == timezone.utc
    )


def test_non_utc_timestamp_normalized():
    hawaii = timezone(timedelta(hours=-10))

    local_time = QUOTE_TIME.astimezone(hawaii)

    metadata = make_metadata(
        underlying_quote_timestamp=local_time,
    )

    assert metadata.underlying_quote_timestamp == QUOTE_TIME

    assert (
        metadata.underlying_quote_timestamp.tzinfo
        == timezone.utc
    )


def test_naive_timestamp_rejected():
    naive = QUOTE_TIME.replace(tzinfo=None)

    with pytest.raises(ValidationError):
        make_metadata(
            underlying_quote_timestamp=naive,
        )


def test_unknown_timestamp_preserved():
    metadata = make_metadata(
        underlying_quote_timestamp=None,
    )

    assert metadata.underlying_quote_timestamp is None


def test_iso_timestamp_accepted():
    metadata = make_metadata(
        underlying_quote_timestamp=QUOTE_TIME.isoformat(),
    )

    assert metadata.underlying_quote_timestamp == QUOTE_TIME


@pytest.mark.parametrize(
    "value",
    [
        "",
        "invalid",
        "2026-12-07T22:10:49",
    ],
)
def test_invalid_timestamp_rejected(value):
    with pytest.raises(ValidationError):
        make_metadata(
            underlying_quote_timestamp=value,
        )


# ============================================================
# Model boundaries
# ============================================================


def test_unknown_field_rejected():
    with pytest.raises(ValidationError):
        make_metadata(unexpected_field=True)


def test_metadata_is_frozen():
    metadata = make_metadata()

    with pytest.raises(ValidationError):
        metadata.is_delayed = True


def test_timestamp_is_frozen():
    metadata = make_metadata()

    with pytest.raises(ValidationError):
        metadata.underlying_quote_timestamp = None


# ============================================================
# Serialization
# ============================================================


def test_complete_metadata_json_round_trip():
    original = make_metadata()

    restored = OptionChainMetadata.model_validate_json(
        original.model_dump_json(),
    )

    assert restored == original


def test_unknown_metadata_json_round_trip():
    original = OptionChainMetadata()

    restored = OptionChainMetadata.model_validate_json(
        original.model_dump_json(),
    )

    assert restored == original


def test_serialized_metadata_contains_all_fields():
    metadata = make_metadata()

    payload = metadata.model_dump(mode="json")

    assert set(payload) == {
        "is_delayed",
        "is_truncated",
        "underlying_is_delayed",
        "underlying_quote_timestamp",
    }

    assert payload["is_delayed"] is False
    assert payload["is_truncated"] is False
    assert payload["underlying_is_delayed"] is False
