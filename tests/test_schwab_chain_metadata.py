"""Regression tests for Schwab chain metadata."""

from copy import deepcopy
from datetime import datetime, timezone

import pytest

from app.data.chain_metadata import OptionChainMetadata
from app.data.providers.schwab_metadata import (
    normalize_chain_metadata,
)


QUOTE_TIMESTAMP = 1796681449049

QUOTE_TIME = datetime.fromtimestamp(
    QUOTE_TIMESTAMP / 1000,
    tz=timezone.utc,
)


def make_payload(**overrides):
    payload = {
        "symbol": "SPY",
        "status": "SUCCESS",
        "isDelayed": False,
        "isChainTruncated": False,
        "underlyingPrice": 720.83,
        "underlying": {
            "symbol": "SPY",
            "quoteTime": QUOTE_TIMESTAMP,
            "delayed": False,
        },
    }

    payload.update(overrides)

    return payload


# ============================================================
# Complete and incomplete metadata
# ============================================================


def test_complete_chain_metadata():
    metadata = normalize_chain_metadata(
        make_payload()
    )

    assert metadata.is_delayed is False
    assert metadata.is_truncated is False
    assert metadata.underlying_is_delayed is False

    assert (
        metadata.underlying_quote_timestamp
        == QUOTE_TIME
    )


def test_missing_metadata_remains_unknown():
    metadata = normalize_chain_metadata({})

    assert metadata == OptionChainMetadata()


def test_delayed_chain_preserved():
    metadata = normalize_chain_metadata(
        make_payload(isDelayed=True)
    )

    assert metadata.is_delayed is True


def test_truncated_chain_preserved():
    metadata = normalize_chain_metadata(
        make_payload(isChainTruncated=True)
    )

    assert metadata.is_truncated is True


def test_delayed_underlying_preserved():
    payload = make_payload()

    payload["underlying"]["delayed"] = True

    metadata = normalize_chain_metadata(payload)

    assert metadata.underlying_is_delayed is True


def test_independent_delay_indicators():
    payload = make_payload(isDelayed=False)

    payload["underlying"]["delayed"] = True

    metadata = normalize_chain_metadata(payload)

    assert metadata.is_delayed is False
    assert metadata.underlying_is_delayed is True


def test_missing_underlying_delay_not_inferred():
    payload = make_payload()

    payload["underlying"].pop("delayed")

    metadata = normalize_chain_metadata(payload)

    assert metadata.is_delayed is False
    assert metadata.underlying_is_delayed is None


# ============================================================
# Strict boolean normalization
# ============================================================


@pytest.mark.parametrize(
    "raw_field, normalized_field",
    [
        ("isDelayed", "is_delayed"),
        ("isChainTruncated", "is_truncated"),
    ],
)
@pytest.mark.parametrize(
    "value",
    [0, 1, "false", "true", [], {}, None],
)
def test_invalid_chain_flags_remain_unknown(
    raw_field,
    normalized_field,
    value,
):
    metadata = normalize_chain_metadata(
        make_payload(**{raw_field: value})
    )

    assert getattr(
        metadata,
        normalized_field,
    ) is None


@pytest.mark.parametrize(
    "value",
    [0, 1, "false", "true", [], {}, None],
)
def test_invalid_underlying_flag_remains_unknown(value):
    payload = make_payload()

    payload["underlying"]["delayed"] = value

    metadata = normalize_chain_metadata(payload)

    assert metadata.underlying_is_delayed is None


# ============================================================
# Underlying quote timestamps
# ============================================================


@pytest.mark.parametrize(
    "value",
    [
        QUOTE_TIMESTAMP,
        float(QUOTE_TIMESTAMP),
    ],
)
def test_valid_timestamp_normalized(value):
    payload = make_payload()

    payload["underlying"]["quoteTime"] = value

    metadata = normalize_chain_metadata(payload)

    assert (
        metadata.underlying_quote_timestamp
        == QUOTE_TIME
    )

    assert (
        metadata.underlying_quote_timestamp.tzinfo
        == timezone.utc
    )


@pytest.mark.parametrize(
    "value",
    [
        None,
        True,
        False,
        0,
        -1,
        "",
        "1796681449049",
        [],
        {},
        float("nan"),
        float("inf"),
        float("-inf"),
        10**400,
        10**20,
        QUOTE_TIMESTAMP + 0.5,
    ],
)
def test_invalid_timestamp_remains_unknown(value):
    payload = make_payload()

    payload["underlying"]["quoteTime"] = value

    metadata = normalize_chain_metadata(payload)

    assert metadata.underlying_quote_timestamp is None


def test_missing_quote_timestamp_remains_unknown():
    payload = make_payload()

    payload["underlying"].pop("quoteTime")

    metadata = normalize_chain_metadata(payload)

    assert metadata.underlying_quote_timestamp is None


def test_trade_timestamp_not_used_as_quote_timestamp():
    payload = make_payload()

    payload["underlying"].pop("quoteTime")

    payload["underlying"]["tradeTime"] = (
        QUOTE_TIMESTAMP
    )

    metadata = normalize_chain_metadata(payload)

    assert metadata.underlying_quote_timestamp is None


def test_quote_timestamp_takes_precedence():
    payload = make_payload()

    payload["underlying"]["tradeTime"] = (
        QUOTE_TIMESTAMP + 10000
    )

    metadata = normalize_chain_metadata(payload)

    assert (
        metadata.underlying_quote_timestamp
        == QUOTE_TIME
    )


def test_old_timestamp_preserved():
    payload = make_payload()

    payload["underlying"]["quoteTime"] = (
        QUOTE_TIMESTAMP - 3600000
    )

    metadata = normalize_chain_metadata(payload)

    assert metadata.underlying_quote_timestamp == (
        datetime.fromtimestamp(
            (QUOTE_TIMESTAMP - 3600000) / 1000,
            tz=timezone.utc,
        )
    )


def test_future_timestamp_preserved():
    payload = make_payload()

    payload["underlying"]["quoteTime"] = (
        QUOTE_TIMESTAMP + 3600000
    )

    metadata = normalize_chain_metadata(payload)

    assert metadata.underlying_quote_timestamp == (
        datetime.fromtimestamp(
            (QUOTE_TIMESTAMP + 3600000) / 1000,
            tz=timezone.utc,
        )
    )


# ============================================================
# Malformed underlying metadata
# ============================================================


@pytest.mark.parametrize(
    "value",
    [None, [], "", "SPY", 100, True],
)
def test_invalid_underlying_remains_unknown(value):
    metadata = normalize_chain_metadata(
        make_payload(underlying=value)
    )

    assert metadata.is_delayed is False
    assert metadata.is_truncated is False
    assert metadata.underlying_is_delayed is None
    assert metadata.underlying_quote_timestamp is None


def test_missing_underlying_remains_unknown():
    payload = make_payload()

    payload.pop("underlying")

    metadata = normalize_chain_metadata(payload)

    assert metadata.underlying_is_delayed is None
    assert metadata.underlying_quote_timestamp is None


def test_contract_count_does_not_establish_completeness():
    payload = make_payload()

    payload.pop("isChainTruncated")
    payload["numberOfContracts"] = 10

    metadata = normalize_chain_metadata(payload)

    assert metadata.is_truncated is None


# ============================================================
# Normalization boundaries
# ============================================================


def test_input_payload_is_not_modified():
    payload = make_payload()

    original = deepcopy(payload)

    normalize_chain_metadata(payload)

    assert payload == original


@pytest.mark.parametrize(
    "value",
    [None, [], "invalid", 100, True],
)
def test_invalid_top_level_payload_rejected(value):
    with pytest.raises(ValueError):
        normalize_chain_metadata(value)


def test_normalized_metadata_json_round_trip():
    original = normalize_chain_metadata(
        make_payload()
    )

    restored = OptionChainMetadata.model_validate_json(
        original.model_dump_json()
    )

    assert restored == original
