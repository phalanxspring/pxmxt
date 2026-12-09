"""Independent financial evidence authorization regression."""

from dataclasses import replace
from datetime import timedelta

import pytest

from app.analytics.portfolio_risk_report import (
    GreekExposureLimits,
    build_portfolio_risk_report,
)
from app.monitoring.change_detection import (
    compare_monitoring_snapshots,
)
from app.monitoring.completeness import EvaluationState

from tests.test_monitoring_availability import (
    KEY as AVAILABILITY_KEY,
    availability_alert,
)
from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
)
from tests.test_unified_monitoring import (
    assessment_for,
    combine,
    identity,
)


SCOPES = ("portfolio", "underlying", "position")


def configured_report(portfolio, market_data, timestamp, scope):
    position = portfolio.positions[0]

    if scope == "portfolio":
        limits = permissive_limits(max_gross_gamma=100.0)
        check_identity = ("Gross gamma", "", "")
    elif scope == "underlying":
        limits = permissive_limits(
            default_underlying_greek_limits=GreekExposureLimits(
                max_gross_gamma=100.0,
            ),
        )
        check_identity = (
            "Gross gamma",
            position.underlying_symbol,
            "",
        )
    else:
        limits = permissive_limits(
            default_position_greek_limits=GreekExposureLimits(
                max_gross_gamma=100.0,
            ),
        )
        check_identity = (
            "Gross gamma",
            position.underlying_symbol,
            position.position_id,
        )

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        evaluated_at=timestamp,
        limits=limits,
    )

    assert report.has_complete_check_coverage
    assert check_identity in report.check_manifest.expected_identities

    return report, check_identity


def set_observation(report, check_identity, status, observed):
    matches = [
        check
        for check in report.checks
        if check.identity == check_identity
    ]

    assert len(matches) == 1

    return replace(
        report,
        checks=tuple(
            replace(
                check,
                status=status,
                observed=observed,
                observation_state=None,
                message="Regression observation.",
            )
            if check.identity == check_identity
            else check
            for check in report.checks
        ),
    )


def remove_requirement(report, check_identity):
    return replace(
        report,
        check_manifest=replace(
            report.check_manifest,
            expected_identities=tuple(
                item
                for item in report.check_manifest.expected_identities
                if item != check_identity
            ),
        ),
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize(
    "mode",
    (
        "complete",
        "unexpected",
        "no_manifest",
        "missing_check",
        "missing_other",
    ),
)
def test_individual_clearance_authorization(strategy, scope, mode):
    portfolio, market_data = make_portfolio(strategy)

    previous_at = CUTOFF - timedelta(minutes=16)
    current_at = CUTOFF - timedelta(minutes=15)

    previous_report, check_identity = configured_report(
        portfolio, market_data, previous_at, scope,
    )

    previous_report = set_observation(
        previous_report, check_identity, "BREACH", 120.0,
    )

    previous = combine(
        assessment_for(portfolio, previous_at),
        previous_report,
    )

    key = ("greek_exposure", *check_identity)

    assert previous.completeness.was_evaluated(key)
    assert any(identity(alert) == key for alert in previous.alerts)

    report, current_identity = configured_report(
        portfolio, market_data, current_at, scope,
    )

    assert current_identity == check_identity

    report = set_observation(
        report, check_identity, "PASS", 0.0,
    )

    if mode == "unexpected":
        report = remove_requirement(report, check_identity)

    elif mode == "no_manifest":
        report = replace(report, check_manifest=None)

    elif mode == "missing_check":
        report = replace(
            report,
            checks=tuple(
                check for check in report.checks
                if check.identity != check_identity
            ),
        )

    elif mode == "missing_other":
        other = next(
            check.identity
            for check in report.checks
            if check.identity != check_identity
        )

        report = replace(
            report,
            checks=tuple(
                check for check in report.checks
                if check.identity != other
            ),
        )

    current = combine(
        assessment_for(portfolio, current_at),
        report,
    )

    authorized = mode in ("complete", "missing_other")

    assert current.completeness.can_resolve(key) is authorized

    expected_state = (
        EvaluationState.EVALUATED
        if authorized
        else EvaluationState.NOT_EVALUATED
    )

    assert current.completeness.state_for(key) == expected_state

    assert not any(
        identity(alert) == key
        for alert in current.alerts
    )

    assert current.completeness.can_resolve(
        AVAILABILITY_KEY
    ) is (mode == "complete")

    assert (availability_alert(current) is None) is (
        mode == "complete"
    )

    changes = compare_monitoring_snapshots(previous, current)

    resolved = any(
        change.alert_key == key
        and change.change_type.value == "resolved"
        for change in changes.changes
    )

    assert resolved is authorized


@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize("mode", ("unexpected", "no_manifest"))
@pytest.mark.parametrize(
    "old_status,old_value,new_status,new_value,expected",
    (
        ("BREACH", 120.0, "WARNING", 90.0, None),
        ("BREACH", 150.0, "BREACH", 110.0, None),
        ("WARNING", 90.0, "BREACH", 120.0, "worsened"),
        ("BREACH", 120.0, "BREACH", 150.0, "worsened"),
    ),
)
def test_unauthorized_improvement_and_visible_deterioration(
    scope,
    mode,
    old_status,
    old_value,
    new_status,
    new_value,
    expected,
):
    portfolio, market_data = make_portfolio("long_call")

    previous_at = CUTOFF - timedelta(minutes=16)
    current_at = CUTOFF - timedelta(minutes=15)

    report, check_identity = configured_report(
        portfolio, market_data, previous_at, scope,
    )

    previous = combine(
        assessment_for(portfolio, previous_at),
        set_observation(
            report, check_identity, old_status, old_value,
        ),
    )

    report, check_identity = configured_report(
        portfolio, market_data, current_at, scope,
    )

    report = set_observation(
        report, check_identity, new_status, new_value,
    )

    if mode == "unexpected":
        report = remove_requirement(report, check_identity)
    else:
        report = replace(report, check_manifest=None)

    current = combine(
        assessment_for(portfolio, current_at),
        report,
    )

    key = ("greek_exposure", *check_identity)

    assert current.completeness.state_for(
        key
    ) == EvaluationState.NOT_EVALUATED

    assert not current.completeness.was_evaluated(key)
    assert not current.completeness.can_resolve(key)

    alert, = [
        alert for alert in current.alerts
        if identity(alert) == key
    ]

    assert alert.observed_value == new_value
    assert alert.severity.value == (
        "critical" if new_status == "BREACH" else "warning"
    )

    changes = compare_monitoring_snapshots(previous, current)

    matching = [
        change.change_type.value
        for change in changes.changes
        if change.alert_key == key
    ]

    assert matching == ([] if expected is None else [expected])


@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize("status", ("PASS", "WARNING", "BREACH"))
@pytest.mark.parametrize("manifest_present", (True, False))
def test_duplicate_identity_rejected(
    scope, status, manifest_present,
):
    portfolio, market_data = make_portfolio("long_call")
    timestamp = CUTOFF - timedelta(minutes=15)

    report, check_identity = configured_report(
        portfolio, market_data, timestamp, scope,
    )

    report = set_observation(
        report, check_identity, status, 90.0,
    )

    duplicate = next(
        check for check in report.checks
        if check.identity == check_identity
    )

    report = replace(
        report,
        checks=(*report.checks, duplicate),
        check_manifest=(
            report.check_manifest if manifest_present else None
        ),
    )

    with pytest.raises(ValueError, match="Duplicate risk-check identity"):
        combine(assessment_for(portfolio, timestamp), report)
