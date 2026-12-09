from dataclasses import FrozenInstanceError, replace
from datetime import timedelta

import pytest

from app.analytics.portfolio_risk_report import (
    GreekExposureLimits,
    PositionGreekLimitConfig,
    UnderlyingGreekLimitConfig,
    RiskLimitConfig,
    build_portfolio_risk_report,
)

from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
)


FIELDS = (
    "max_abs_delta",
    "max_abs_gamma",
    "max_abs_theta",
    "max_abs_vega",
    "max_abs_rho",
    "max_gross_delta",
    "max_gross_gamma",
    "max_gross_theta",
    "max_gross_vega",
    "max_gross_rho",
)


def test_default_disabled():
    config = RiskLimitConfig()

    assert config.default_position_greek_limits is None
    assert config.position_greek_limits == ()
    assert config.greek_limits_for_position("P001") is None


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("value", [0.0, 1.0, 1000.0])
def test_supported_thresholds(field, value):
    exposure = GreekExposureLimits(**{field: value})

    entry = PositionGreekLimitConfig("P001", exposure)

    config = RiskLimitConfig(
        position_greek_limits=(entry,),
    )

    resolved = config.greek_limits_for_position("P001")

    assert resolved is exposure
    assert getattr(resolved, field) == value
    assert resolved.enabled


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize(
    "value",
    [
        -1,
        float("nan"),
        float("inf"),
        float("-inf"),
        True,
        "100",
    ],
)
def test_invalid_thresholds(field, value):
    with pytest.raises(ValueError):
        GreekExposureLimits(**{field: value})


@pytest.mark.parametrize(
    "position_id",
    ["P001", "p001", " P001 ", "trade:001", "123"],
)
def test_exact_identity_preserved(position_id):
    exposure = GreekExposureLimits(max_abs_delta=10)

    entry = PositionGreekLimitConfig(
        position_id,
        exposure,
    )

    assert entry.position_id == position_id

    config = RiskLimitConfig(
        position_greek_limits=(entry,),
    )

    assert (
        config.greek_limits_for_position(position_id)
        is exposure
    )


@pytest.mark.parametrize(
    "position_id",
    [None, "", " ", "\t", 123, True, [], {}],
)
def test_invalid_position_identity(position_id):
    with pytest.raises(ValueError):
        PositionGreekLimitConfig(
            position_id,
            GreekExposureLimits(),
        )

    with pytest.raises(ValueError):
        RiskLimitConfig().greek_limits_for_position(
            position_id
        )


@pytest.mark.parametrize(
    "value",
    [None, {}, [], 100, True, "invalid"],
)
def test_invalid_explicit_limits(value):
    with pytest.raises(ValueError):
        PositionGreekLimitConfig("P001", value)


@pytest.mark.parametrize(
    "value",
    [{}, [], 100, True, "invalid"],
)
def test_invalid_default_limits(value):
    with pytest.raises(ValueError):
        RiskLimitConfig(
            default_position_greek_limits=value,
        )


@pytest.mark.parametrize(
    "value",
    [None, [], {}, "invalid", 100, True],
)
def test_invalid_collection(value):
    with pytest.raises(ValueError):
        RiskLimitConfig(position_greek_limits=value)


@pytest.mark.parametrize(
    "value",
    [None, {}, [], 100, True, "invalid"],
)
def test_invalid_collection_entries(value):
    with pytest.raises(ValueError):
        RiskLimitConfig(
            position_greek_limits=(value,),
        )


def test_default_resolution():
    default = GreekExposureLimits(max_abs_delta=100)

    config = RiskLimitConfig(
        default_position_greek_limits=default,
    )

    assert config.greek_limits_for_position("P001") is default
    assert config.greek_limits_for_position("P002") is default


def test_explicit_replaces_complete_default():
    default = GreekExposureLimits(
        max_abs_delta=100,
        max_gross_gamma=200,
    )

    explicit = GreekExposureLimits(max_abs_theta=50)

    config = RiskLimitConfig(
        default_position_greek_limits=default,
        position_greek_limits=(
            PositionGreekLimitConfig("P001", explicit),
        ),
    )

    resolved = config.greek_limits_for_position("P001")

    assert resolved is explicit
    assert resolved.max_abs_delta is None
    assert resolved.max_gross_gamma is None
    assert resolved.max_abs_theta == 50

    assert config.greek_limits_for_position("P002") is default


def test_explicit_disable():
    default = GreekExposureLimits(max_abs_delta=100)
    disabled = GreekExposureLimits()

    config = RiskLimitConfig(
        default_position_greek_limits=default,
        position_greek_limits=(
            PositionGreekLimitConfig("P001", disabled),
        ),
    )

    assert config.greek_limits_for_position("P001") is disabled
    assert not config.greek_limits_for_position("P001").enabled
    assert config.greek_limits_for_position("P002").enabled


def test_duplicate_ids_rejected():
    entry = PositionGreekLimitConfig(
        "P001",
        GreekExposureLimits(),
    )

    with pytest.raises(ValueError, match="unique"):
        RiskLimitConfig(
            position_greek_limits=(entry, entry),
        )


def test_case_and_whitespace_distinct():
    entries = tuple(
        PositionGreekLimitConfig(
            position_id,
            GreekExposureLimits(max_abs_delta=index),
        )
        for index, position_id in enumerate(
            ("P001", "p001", " P001 "),
            1,
        )
    )

    config = RiskLimitConfig(
        position_greek_limits=entries,
    )

    for entry in entries:
        assert (
            config.greek_limits_for_position(
                entry.position_id
            )
            is entry.limits
        )


def test_configuration_immutable():
    entry = PositionGreekLimitConfig(
        "P001",
        GreekExposureLimits(max_abs_delta=10),
    )

    config = RiskLimitConfig(
        position_greek_limits=(entry,),
    )

    with pytest.raises(FrozenInstanceError):
        entry.position_id = "P002"

    with pytest.raises(FrozenInstanceError):
        entry.limits.max_abs_delta = 20

    with pytest.raises(FrozenInstanceError):
        config.position_greek_limits = ()


def test_underlying_configuration_independent():
    underlying = GreekExposureLimits(max_abs_delta=100)
    position = GreekExposureLimits(max_abs_delta=10)

    config = RiskLimitConfig(
        underlying_greek_limits=(
            UnderlyingGreekLimitConfig("SPY", underlying),
        ),
        position_greek_limits=(
            PositionGreekLimitConfig("P001", position),
        ),
    )

    assert config.greek_limits_for_underlying("spy") is underlying
    assert config.greek_limits_for_position("P001") is position


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", range(8))
def test_position_configuration_preserves_unscoped_report(strategy, dte):
    portfolio, market_data = make_portfolio(strategy)

    timestamp = CUTOFF - timedelta(
        days=dte,
        minutes=30,
    )

    baseline_limits = permissive_limits()

    baseline = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=baseline_limits,
        evaluated_at=timestamp,
    )

    configured_limits = replace(
        baseline_limits,
        default_position_greek_limits=(
            GreekExposureLimits(max_gross_gamma=0)
        ),
        position_greek_limits=(
            PositionGreekLimitConfig(
                portfolio.positions[0].position_id,
                GreekExposureLimits(max_abs_delta=0),
            ),
        ),
    )

    configured = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=configured_limits,
        evaluated_at=timestamp,
    )

    # Explicit position configuration replaces the complete
    # default without modifying unrelated risk calculations.

    position = portfolio.positions[0]

    scoped_checks = tuple(
        check
        for check in configured.checks
        if check.position_id is not None
    )

    check, = scoped_checks

    assert check.metric == "Absolute delta"
    assert check.scope == "position"
    assert check.position_id == position.position_id
    assert check.underlying_symbol == position.underlying_symbol
    assert check.limit == 0.0

    expected_delta = abs(
        configured.greek_breakdown.position_greeks[0]
        .greeks.delta
    )

    assert check.observed == pytest.approx(expected_delta)

    assert check.status == (
        "BREACH" if expected_delta > 0.0 else "PASS"
    )

    unscoped_checks = tuple(
        entry
        for entry in configured.checks
        if entry.position_id is None
    )

    assert unscoped_checks == baseline.checks

    expected_status = (
        "BREACH"
        if check.status == "BREACH"
        else baseline.overall_status
    )

    assert configured.overall_status == expected_status

    # Both independently constructed reports must provide
    # complete coverage of their configured requirements.

    assert baseline.check_manifest is not None
    assert configured.check_manifest is not None

    assert baseline.has_complete_check_coverage
    assert configured.has_complete_check_coverage

    baseline_identities = (
        baseline.check_manifest.expected_identities
    )

    configured_identities = (
        configured.check_manifest.expected_identities
    )

    expected_scoped_identity = (
        "Absolute delta",
        position.underlying_symbol,
        position.position_id,
    )

    assert check.identity == expected_scoped_identity

    assert configured_identities == tuple(sorted(
        (*baseline_identities, expected_scoped_identity)
    ))

    # Removing a required check must not silently remove
    # its independent manifest requirement.

    incomplete = replace(
        configured,
        checks=unscoped_checks,
    )

    assert incomplete.check_manifest == configured.check_manifest
    assert not incomplete.has_complete_check_coverage

    coverage = incomplete.check_coverage

    assert coverage is not None
    assert not coverage.complete
    assert coverage.missing_identities == (
        expected_scoped_identity,
    )
    assert coverage.unexpected_identities == ()
    assert coverage.duplicate_identities == ()

    # Project the independently constructed manifest onto
    # the same unscoped configuration as the baseline.

    projected_manifest = replace(
        configured.check_manifest,
        expected_identities=tuple(
            identity
            for identity in configured_identities
            if not identity[2]
        ),
    )

    assert projected_manifest == baseline.check_manifest

    # Every unrelated report field must remain unchanged.

    projected = replace(
        configured,
        checks=unscoped_checks,
        overall_status=baseline.overall_status,
        check_manifest=projected_manifest,
    )

    assert projected.has_complete_check_coverage
    assert projected == baseline
