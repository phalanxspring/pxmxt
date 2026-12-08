"""Regression tests for raw Schwab contract accounting."""

from copy import deepcopy
from datetime import timedelta
from unittest.mock import Mock

import pytest

from app.data.resource_limits import (
    MarketDataResourceLimitError,
)

from app.data.providers import schwab
from app.data.providers.schwab import SchwabDataError

from test_schwab_provider_limits import (
    EXPIRATION,
    make_entry,
    make_payload,
    make_provider,
)


@pytest.mark.parametrize("count", [0, 1, 2, 5])
def test_matching_reported_count_is_accepted(count):
    payload = make_payload(put_count=count)
    payload["numberOfContracts"] = count

    provider, _ = make_provider(payload)
    chain = provider.get_option_chain("TEST")

    assert len(chain.contracts) == count


@pytest.mark.parametrize("count", [0, 1, 3, 100])
def test_mismatched_reported_count_is_rejected(count):
    payload = make_payload(put_count=2)
    payload["numberOfContracts"] = count

    provider, _ = make_provider(payload)

    with pytest.raises(SchwabDataError, match="(?i)count"):
        provider.get_option_chain("TEST")


@pytest.mark.parametrize(
    "count",
    [
        -1,
        True,
        False,
        2.0,
        2.5,
        "2",
        "",
        [],
        {},
        float("nan"),
        float("inf"),
    ],
)
def test_malformed_reported_count_is_rejected(count):
    payload = make_payload(put_count=2)
    payload["numberOfContracts"] = count

    provider, _ = make_provider(payload)

    with pytest.raises(SchwabDataError, match="(?i)count"):
        provider.get_option_chain("TEST")


def test_missing_reported_count_is_accepted():
    payload = make_payload(put_count=2)

    provider, _ = make_provider(payload)
    chain = provider.get_option_chain("TEST")

    assert len(chain.contracts) == 2


def test_null_reported_count_is_unknown():
    payload = make_payload(put_count=2)
    payload["numberOfContracts"] = None

    provider, _ = make_provider(payload)
    chain = provider.get_option_chain("TEST")

    assert len(chain.contracts) == 2


def test_reported_count_includes_excluded_option_types():
    payload = make_payload(
        put_count=2,
        call_count=3,
    )
    payload["numberOfContracts"] = 5

    provider, _ = make_provider(payload)
    chain = provider.get_option_chain(
        "TEST",
        option_type="put",
    )

    assert len(chain.contracts) == 2


def test_reported_count_cannot_ignore_excluded_types():
    payload = make_payload(
        put_count=2,
        call_count=3,
    )
    payload["numberOfContracts"] = 2

    provider, _ = make_provider(payload)

    with pytest.raises(SchwabDataError, match="(?i)count"):
        provider.get_option_chain(
            "TEST",
            option_type="put",
        )


def test_raw_limit_includes_excluded_option_types():
    payload = make_payload(
        put_count=2,
        call_count=3,
    )

    provider, _ = make_provider(
        payload,
        max_contracts=2,
    )

    with pytest.raises(
        MarketDataResourceLimitError,
        match="normalization limit",
    ):
        provider.get_option_chain(
            "TEST",
            option_type="put",
        )


def test_raw_limit_includes_excluded_expirations():
    payload = make_payload(put_count=2)

    later = EXPIRATION + timedelta(days=60)
    key = f"{later.isoformat()}:90"

    payload["putExpDateMap"][key] = {
        "95.0": [
            make_entry(
                "L1",
                strike=95.0,
                expiration=later,
            )
        ]
    }

    provider, _ = make_provider(
        payload,
        max_contracts=2,
    )

    with pytest.raises(
        MarketDataResourceLimitError,
        match="normalization limit",
    ):
        provider.get_option_chain(
            "TEST",
            to_date=EXPIRATION,
        )


def test_raw_limit_boundary_preserves_scope_filtering():
    payload = make_payload(
        put_count=2,
        call_count=3,
    )

    provider, _ = make_provider(
        payload,
        max_contracts=5,
    )

    chain = provider.get_option_chain(
        "TEST",
        option_type="put",
    )

    assert len(chain.contracts) == 2


def test_oversized_raw_chain_constructs_no_quotes(
    monkeypatch,
):
    constructor = Mock(
        wraps=schwab.OptionQuote,
    )

    monkeypatch.setattr(
        schwab,
        "OptionQuote",
        constructor,
    )

    provider, _ = make_provider(
        make_payload(
            put_count=2,
            call_count=2,
        ),
        max_contracts=3,
    )

    with pytest.raises(
        MarketDataResourceLimitError,
        match="normalization limit",
    ):
        provider.get_option_chain("TEST")

    constructor.assert_not_called()


def test_count_mismatch_constructs_no_quotes(
    monkeypatch,
):
    constructor = Mock(
        wraps=schwab.OptionQuote,
    )

    monkeypatch.setattr(
        schwab,
        "OptionQuote",
        constructor,
    )

    payload = make_payload(put_count=2)
    payload["numberOfContracts"] = 3

    provider, _ = make_provider(payload)

    with pytest.raises(SchwabDataError, match="(?i)count"):
        provider.get_option_chain("TEST")

    constructor.assert_not_called()


@pytest.mark.parametrize(
    "invalid_map",
    [None, [], "invalid", 123],
)
def test_excluded_expiration_map_must_be_valid(
    invalid_map,
):
    payload = make_payload(put_count=2)
    payload["callExpDateMap"] = invalid_map

    provider, _ = make_provider(payload)

    with pytest.raises(SchwabDataError):
        provider.get_option_chain(
            "TEST",
            option_type="put",
        )


@pytest.mark.parametrize(
    "invalid_entries",
    [None, {}, "invalid", 123],
)
def test_excluded_contract_batch_must_be_valid(
    invalid_entries,
):
    payload = make_payload(put_count=2)
    key = f"{EXPIRATION.isoformat()}:30"

    payload["callExpDateMap"][key]["90.0"] = (
        invalid_entries
    )

    provider, _ = make_provider(payload)

    with pytest.raises(SchwabDataError):
        provider.get_option_chain(
            "TEST",
            option_type="put",
        )


def test_excluded_contract_entry_must_be_valid():
    payload = make_payload(put_count=2)
    key = f"{EXPIRATION.isoformat()}:30"

    payload["callExpDateMap"][key]["90.0"] = [
        None
    ]

    provider, _ = make_provider(payload)

    with pytest.raises(SchwabDataError):
        provider.get_option_chain(
            "TEST",
            option_type="put",
        )


def test_accounting_does_not_mutate_provider_payload():
    payload = make_payload(
        put_count=2,
        call_count=3,
    )
    payload["numberOfContracts"] = 5

    original = deepcopy(payload)

    provider, _ = make_provider(payload)
    provider.get_option_chain(
        "TEST",
        option_type="put",
    )

    assert payload == original
