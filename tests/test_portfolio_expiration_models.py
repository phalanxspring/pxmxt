"""Regression tests for portfolio expiration domain models."""

from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from itertools import product

import pytest

from app.analytics.portfolio_expiration import (
    ExpirationStatus,
    ExpirationThresholds,
    LegExpirationAssessment,
    PositionExpirationAssessment,
    PortfolioExpirationAssessment,
)


NOW = datetime(
    2026, 12, 11, 20, 0, tzinfo=timezone.utc
)

STATUS = ExpirationStatus

STATUSES = (
    STATUS.ACTIVE,
    STATUS.APPROACHING_EXPIRATION,
    STATUS.IMMINENT_EXPIRATION,
    STATUS.TIMING_UNAVAILABLE,
    STATUS.RECONCILIATION_REQUIRED,
)

PRIORITY = {
    status: index
    for index, status in enumerate(STATUSES)
}

INVALID_SECONDS = (
    -1,
    -0.000001,
    float("nan"),
    float("inf"),
    float("-inf"),
    True,
    False,
    None,
    "3600",
    [],
    {},
    10**400,
    -(10**400),
)


def make_leg(status=STATUS.ACTIVE, index=0, now=NOW):
    if status is STATUS.TIMING_UNAVAILABLE:
        return LegExpirationAssessment(
            leg_index=index,
            evaluated_at=now,
            status=status,
            diagnostic="Contract timing unavailable.",
        )

    remaining = {
        STATUS.ACTIVE: 172800.0,
        STATUS.APPROACHING_EXPIRATION: 7200.0,
        STATUS.IMMINENT_EXPIRATION: 1800.0,
        STATUS.RECONCILIATION_REQUIRED: 0.0,
    }[status]

    return LegExpirationAssessment(
        leg_index=index,
        evaluated_at=now,
        status=status,
        valuation_expiry_at=now + timedelta(
            seconds=remaining
        ),
        remaining_seconds=remaining,
    )


def make_position(
    *statuses,
    position_id="P001",
    symbol="SPY",
    now=NOW,
):
    return PositionExpirationAssessment(
        position_id=position_id,
        underlying_symbol=symbol,
        evaluated_at=now,
        legs=tuple(
            make_leg(status, index, now)
            for index, status in enumerate(statuses)
        ),
    )


def make_portfolio(*positions, now=NOW):
    return PortfolioExpirationAssessment(
        evaluated_at=now,
        positions=tuple(positions),
    )


@pytest.mark.parametrize(
    ("remaining", "expected"),
    (
        (0.0, STATUS.RECONCILIATION_REQUIRED),
        (0.000001, STATUS.IMMINENT_EXPIRATION),
        (3599.999999, STATUS.IMMINENT_EXPIRATION),
        (3600.0, STATUS.IMMINENT_EXPIRATION),
        (3600.000001, STATUS.APPROACHING_EXPIRATION),
        (86399.999999, STATUS.APPROACHING_EXPIRATION),
        (86400.0, STATUS.APPROACHING_EXPIRATION),
        (86400.000001, STATUS.ACTIVE),
        (604800.0, STATUS.ACTIVE),
        (31536000.0, STATUS.ACTIVE),
    ),
)
def test_default_threshold_boundaries(
    remaining, expected
):
    assert ExpirationThresholds().classify(
        remaining
    ) is expected


@pytest.mark.parametrize(
    ("warning", "critical", "remaining", "expected"),
    (
        (0, 0, 0, STATUS.RECONCILIATION_REQUIRED),
        (0, 0, 0.000001, STATUS.ACTIVE),
        (60, 0, 1, STATUS.APPROACHING_EXPIRATION),
        (60, 60, 60, STATUS.IMMINENT_EXPIRATION),
        (60, 60, 60.000001, STATUS.ACTIVE),
        (600, 60, 60, STATUS.IMMINENT_EXPIRATION),
        (600, 60, 61, STATUS.APPROACHING_EXPIRATION),
        (600, 60, 600, STATUS.APPROACHING_EXPIRATION),
        (600, 60, 601, STATUS.ACTIVE),
    ),
)
def test_custom_thresholds(
    warning, critical, remaining, expected
):
    thresholds = ExpirationThresholds(
        warning_seconds=warning,
        critical_seconds=critical,
    )

    assert thresholds.classify(remaining) is expected


@pytest.mark.parametrize("value", INVALID_SECONDS)
@pytest.mark.parametrize(
    "field",
    ("warning_seconds", "critical_seconds"),
)
def test_invalid_thresholds(field, value):
    with pytest.raises(ValueError):
        ExpirationThresholds(**{field: value})


@pytest.mark.parametrize("value", INVALID_SECONDS)
def test_invalid_classification_inputs(value):
    with pytest.raises(ValueError):
        ExpirationThresholds().classify(value)


def test_critical_threshold_cannot_exceed_warning():
    with pytest.raises(ValueError):
        ExpirationThresholds(
            warning_seconds=60,
            critical_seconds=61,
        )


@pytest.mark.parametrize("status", STATUSES)
def test_leg_status_properties(status):
    leg = make_leg(status)

    assert leg.status is status
    assert leg.evaluated_at == NOW

    assert leg.reconciliation_required == (
        status is STATUS.RECONCILIATION_REQUIRED
    )

    assert leg.timing_available == (
        status is not STATUS.TIMING_UNAVAILABLE
    )

    if leg.timing_available:
        assert leg.fractional_days == (
            leg.remaining_seconds / 86400.0
        )
    else:
        assert leg.fractional_days is None
        assert leg.remaining_seconds is None
        assert leg.valuation_expiry_at is None
        assert leg.diagnostic


@pytest.mark.parametrize(
    "offset",
    (
        timedelta(microseconds=-1),
        timedelta(0),
        timedelta(microseconds=1),
        timedelta(days=7),
    ),
)
def test_cutoff_precision(offset):
    evaluated_at = NOW + offset

    remaining = max(
        0.0,
        (NOW - evaluated_at).total_seconds(),
    )

    leg = LegExpirationAssessment(
        leg_index=0,
        evaluated_at=evaluated_at,
        status=ExpirationThresholds().classify(
            remaining
        ),
        valuation_expiry_at=NOW,
        remaining_seconds=remaining,
    )

    assert leg.remaining_seconds == remaining
    assert leg.reconciliation_required == (
        offset >= timedelta(0)
    )


@pytest.mark.parametrize(
    "offset_hours",
    (-10, -5, -4, 0, 1, 5.5, 14),
)
def test_timezone_normalization(offset_hours):
    zone = timezone(
        timedelta(hours=offset_hours)
    )

    local_now = NOW.astimezone(zone)

    leg = make_leg(
        STATUS.ACTIVE,
        now=local_now,
    )

    position = PositionExpirationAssessment(
        position_id="P001",
        underlying_symbol=" spy ",
        evaluated_at=local_now,
        legs=(leg,),
    )

    portfolio = make_portfolio(
        position,
        now=local_now,
    )

    assert leg.evaluated_at == NOW
    assert leg.evaluated_at.tzinfo is timezone.utc
    assert leg.valuation_expiry_at.tzinfo is timezone.utc
    assert position.evaluated_at.tzinfo is timezone.utc
    assert portfolio.evaluated_at.tzinfo is timezone.utc
    assert position.underlying_symbol == "SPY"


@pytest.mark.parametrize(
    "value",
    (None, "2026-12-11", NOW.replace(tzinfo=None)),
)
def test_invalid_evaluation_timestamps(value):
    with pytest.raises(ValueError):
        replace(make_leg(), evaluated_at=value)

    with pytest.raises(ValueError):
        replace(
            make_position(STATUS.ACTIVE),
            evaluated_at=value,
        )

    with pytest.raises(ValueError):
        replace(
            make_portfolio(),
            evaluated_at=value,
        )


@pytest.mark.parametrize(
    "value",
    (-1, True, False, 1.5, "0", None),
)
def test_invalid_leg_index(value):
    with pytest.raises(ValueError):
        replace(make_leg(), leg_index=value)


@pytest.mark.parametrize("value", INVALID_SECONDS)
def test_invalid_leg_remaining_seconds(value):
    with pytest.raises(ValueError):
        replace(make_leg(), remaining_seconds=value)


@pytest.mark.parametrize(
    "value",
    (None, "active", 1, True),
)
def test_invalid_leg_status(value):
    with pytest.raises(ValueError):
        replace(make_leg(), status=value)


@pytest.mark.parametrize(
    "status",
    (
        STATUS.ACTIVE,
        STATUS.APPROACHING_EXPIRATION,
        STATUS.IMMINENT_EXPIRATION,
    ),
)
def test_zero_remaining_requires_reconciliation(status):
    with pytest.raises(ValueError):
        LegExpirationAssessment(
            leg_index=0,
            evaluated_at=NOW,
            status=status,
            valuation_expiry_at=NOW,
            remaining_seconds=0,
        )


def test_positive_remaining_rejects_reconciliation():
    with pytest.raises(ValueError):
        replace(
            make_leg(),
            status=STATUS.RECONCILIATION_REQUIRED,
        )


def test_remaining_seconds_must_match_timestamps():
    with pytest.raises(ValueError):
        replace(
            make_leg(),
            remaining_seconds=100.0,
        )


@pytest.mark.parametrize(
    "field",
    ("valuation_expiry_at", "remaining_seconds"),
)
def test_resolved_timing_requires_both_values(field):
    with pytest.raises(ValueError):
        replace(make_leg(), **{field: None})


@pytest.mark.parametrize(
    "diagnostic",
    (None, "", "   ", 123),
)
def test_unavailable_timing_requires_diagnostic(
    diagnostic,
):
    with pytest.raises(ValueError):
        replace(
            make_leg(STATUS.TIMING_UNAVAILABLE),
            diagnostic=diagnostic,
        )


@pytest.mark.parametrize(
    "changes",
    (
        {"remaining_seconds": 0.0},
        {"valuation_expiry_at": NOW},
        {
            "remaining_seconds": 0.0,
            "valuation_expiry_at": NOW,
        },
    ),
)
def test_unavailable_timing_rejects_resolved_values(
    changes,
):
    with pytest.raises(ValueError):
        replace(
            make_leg(STATUS.TIMING_UNAVAILABLE),
            **changes,
        )


@pytest.mark.parametrize(
    ("first", "second"),
    tuple(product(STATUSES, repeat=2)),
)
def test_position_status_aggregation(first, second):
    position = make_position(first, second)

    assert position.status is max(
        (first, second),
        key=PRIORITY.__getitem__,
    )

    assert position.leg_count == 2

    assert position.reconciliation_leg_count == sum(
        status is STATUS.RECONCILIATION_REQUIRED
        for status in (first, second)
    )

    assert position.unavailable_leg_count == sum(
        status is STATUS.TIMING_UNAVAILABLE
        for status in (first, second)
    )

    known = [
        leg.remaining_seconds
        for leg in position.legs
        if leg.remaining_seconds is not None
    ]

    assert position.minimum_known_remaining_seconds == (
        min(known, default=None)
    )


@pytest.mark.parametrize(
    ("first", "second"),
    tuple(product(STATUSES, repeat=2)),
)
def test_portfolio_status_aggregation(first, second):
    portfolio = make_portfolio(
        make_position(first, position_id="P001"),
        make_position(second, position_id="P002"),
    )

    assert portfolio.status is max(
        (first, second),
        key=PRIORITY.__getitem__,
    )

    assert portfolio.position_count == 2
    assert portfolio.leg_count == 2

    expected_reconciliation = sum(
        status is STATUS.RECONCILIATION_REQUIRED
        for status in (first, second)
    )

    expected_unavailable = sum(
        status is STATUS.TIMING_UNAVAILABLE
        for status in (first, second)
    )

    assert (
        portfolio.reconciliation_position_count
        == expected_reconciliation
    )

    assert (
        portfolio.reconciliation_leg_count
        == expected_reconciliation
    )

    assert (
        portfolio.unavailable_position_count
        == expected_unavailable
    )

    assert (
        portfolio.unavailable_leg_count
        == expected_unavailable
    )

    known = [
        leg.remaining_seconds
        for position in portfolio.positions
        for leg in position.legs
        if leg.remaining_seconds is not None
    ]

    assert portfolio.minimum_known_remaining_seconds == (
        min(known, default=None)
    )


def test_mixed_position_and_leg_counts():
    portfolio = make_portfolio(
        make_position(
            STATUS.RECONCILIATION_REQUIRED,
            STATUS.RECONCILIATION_REQUIRED,
            position_id="P001",
        ),
        make_position(
            STATUS.TIMING_UNAVAILABLE,
            STATUS.TIMING_UNAVAILABLE,
            position_id="P002",
        ),
        make_position(
            STATUS.ACTIVE,
            STATUS.IMMINENT_EXPIRATION,
            position_id="P003",
        ),
    )

    assert portfolio.position_count == 3
    assert portfolio.leg_count == 6
    assert portfolio.reconciliation_position_count == 1
    assert portfolio.reconciliation_leg_count == 2
    assert portfolio.unavailable_position_count == 1
    assert portfolio.unavailable_leg_count == 2
    assert portfolio.minimum_known_remaining_seconds == 0
    assert portfolio.status is STATUS.RECONCILIATION_REQUIRED


def test_empty_portfolio():
    portfolio = make_portfolio()

    assert portfolio.status is STATUS.ACTIVE
    assert portfolio.position_count == 0
    assert portfolio.leg_count == 0
    assert portfolio.reconciliation_position_count == 0
    assert portfolio.reconciliation_leg_count == 0
    assert portfolio.unavailable_position_count == 0
    assert portfolio.unavailable_leg_count == 0
    assert portfolio.minimum_known_remaining_seconds is None


@pytest.mark.parametrize(
    "position_id",
    ("P001", "p001", " P001 "),
)
def test_exact_position_identity(position_id):
    position = make_position(
        STATUS.ACTIVE,
        position_id=position_id,
    )

    assert position.position_id == position_id


def test_distinct_exact_position_identities():
    portfolio = make_portfolio(
        *(
            make_position(
                STATUS.ACTIVE,
                position_id=position_id,
            )
            for position_id in (
                "P001", "p001", " P001 "
            )
        )
    )

    assert portfolio.position_count == 3


def test_duplicate_position_identity_rejected():
    position = make_position(STATUS.ACTIVE)

    with pytest.raises(ValueError):
        make_portfolio(position, position)


@pytest.mark.parametrize(
    "value",
    ("", " ", None, 123),
)
@pytest.mark.parametrize(
    "field",
    ("position_id", "underlying_symbol"),
)
def test_invalid_position_identity(field, value):
    with pytest.raises(ValueError):
        replace(
            make_position(STATUS.ACTIVE),
            **{field: value},
        )


@pytest.mark.parametrize(
    "legs",
    (
        (),
        [],
        (None,),
        (make_leg(index=1),),
        (make_leg(index=0), make_leg(index=0)),
        (make_leg(index=0), make_leg(index=2)),
    ),
)
def test_invalid_position_legs(legs):
    with pytest.raises(ValueError):
        PositionExpirationAssessment(
            position_id="P001",
            underlying_symbol="SPY",
            evaluated_at=NOW,
            legs=legs,
        )


@pytest.mark.parametrize(
    "positions",
    ([], None, (None,), (make_leg(),)),
)
def test_invalid_portfolio_positions(positions):
    with pytest.raises(ValueError):
        PortfolioExpirationAssessment(
            evaluated_at=NOW,
            positions=positions,
        )


def test_leg_timestamp_mismatch():
    with pytest.raises(ValueError):
        PositionExpirationAssessment(
            position_id="P001",
            underlying_symbol="SPY",
            evaluated_at=NOW,
            legs=(
                make_leg(
                    now=NOW + timedelta(microseconds=1)
                ),
            ),
        )


def test_position_timestamp_mismatch():
    with pytest.raises(ValueError):
        make_portfolio(
            make_position(
                STATUS.ACTIVE,
                now=NOW + timedelta(microseconds=1),
            )
        )


@pytest.mark.parametrize(
    ("model", "field", "value"),
    (
        (
            ExpirationThresholds(),
            "warning_seconds",
            1,
        ),
        (
            make_leg(),
            "remaining_seconds",
            0,
        ),
        (
            make_position(STATUS.ACTIVE),
            "position_id",
            "P002",
        ),
        (
            make_portfolio(),
            "positions",
            (),
        ),
    ),
)
def test_models_are_frozen(model, field, value):
    with pytest.raises(FrozenInstanceError):
        setattr(model, field, value)
