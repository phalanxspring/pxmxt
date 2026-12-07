"""Tests for opportunity discovery resource limits."""

from dataclasses import FrozenInstanceError

import pytest

from app.services.opportunity_limits import (
    DEFAULT_OPPORTUNITY_LIMITS,
    OpportunityResourceLimitError,
    OpportunityResourceLimits,
)


def test_default_resource_limits():
    limits = DEFAULT_OPPORTUNITY_LIMITS

    assert limits.max_contracts == 1000
    assert limits.max_pair_evaluations == 10000
    assert limits.max_concurrent_scans == 1
    assert limits.retry_after_seconds == 5


def test_custom_resource_limits():
    limits = OpportunityResourceLimits(
        max_contracts=500,
        max_pair_evaluations=5000,
        max_concurrent_scans=2,
        retry_after_seconds=10,
    )

    assert limits.max_contracts == 500
    assert limits.max_pair_evaluations == 5000
    assert limits.max_concurrent_scans == 2
    assert limits.retry_after_seconds == 10


@pytest.mark.parametrize(
    "field",
    [
        "max_contracts",
        "max_pair_evaluations",
        "max_concurrent_scans",
        "retry_after_seconds",
    ],
)
@pytest.mark.parametrize(
    "value",
    [
        0,
        -1,
        True,
        False,
        1.5,
        "100",
        None,
        float("inf"),
        float("nan"),
    ],
)
def test_invalid_resource_limits(field, value):
    with pytest.raises(ValueError, match=field):
        OpportunityResourceLimits(
            **{field: value}
        )


def test_resource_limits_are_immutable():
    limits = OpportunityResourceLimits()

    with pytest.raises(FrozenInstanceError):
        limits.max_contracts = 5000


def test_resource_limit_error_is_runtime_error():
    assert issubclass(
        OpportunityResourceLimitError,
        RuntimeError,
    )
