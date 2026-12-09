"""Financial evaluation availability regression."""

from dataclasses import replace
from datetime import timedelta

import pytest

from app.analytics.portfolio_risk_report import (
    build_portfolio_risk_report,
)
from app.monitoring.completeness import EvaluationState
from app.monitoring.orchestration import (
    build_unified_monitoring_result,
)
from app.monitoring.change_detection import (
    compare_monitoring_snapshots,
)

from tests.test_unified_monitoring import (
    assessment_for,
    report_for,
    identity,
)

from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
)


KEY = (
    "risk_limit",
    "Financial evaluation unavailable",
    "",
    "",
)


def availability_alert(result):
    matches = [
        alert
        for alert in result.alerts
        if identity(alert) == KEY
    ]

    assert len(matches) <= 1

    return matches[0] if matches else None



def complete_gamma_report(portfolio, market_data, timestamp):
    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        evaluated_at=timestamp,
        limits=permissive_limits(
            max_gross_gamma=100.0,
        ),
    )

    assert report.has_complete_check_coverage

    matches = [
        check for check in report.checks
        if check.identity == ("Gross gamma", "", "")
    ]

    assert len(matches) == 1

    return report


def replace_gamma_observation(report, *, status, observed, message):
    updated = replace(
        report,
        checks=tuple(
            replace(
                check,
                status=status,
                observed=observed,
                message=message,
            )
            if check.identity == ("Gross gamma", "", "")
            else check
            for check in report.checks
        ),
    )

    assert updated.has_complete_check_coverage
    assert len(updated.checks) == len(report.checks)
    assert updated.check_manifest == report.check_manifest

    return updated


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("offset", (-900, -1, 0, 1, 3600))
def test_missing_financial_report(strategy, offset):
    portfolio, _ = make_portfolio(strategy)
    timestamp = CUTOFF + timedelta(seconds=offset)

    result = build_unified_monitoring_result(
        evaluated_at=timestamp,
        expiration_assessment=assessment_for(
            portfolio,
            timestamp,
        ),
    )

    alert = availability_alert(result)

    assert alert is not None
    assert alert.severity.value == "critical"
    assert alert.observed_value == 1.0
    assert alert.threshold_value == 0.0
    assert alert.created_at == timestamp

    assert result.completeness.was_evaluated(KEY)
    assert not result.completeness.can_resolve(KEY)

    assert any(
        alert.category.value == "expiration"
        for alert in result.alerts
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_financial_recovery(strategy):
    portfolio, market_data = make_portfolio(strategy)

    previous_at = CUTOFF - timedelta(minutes=16)
    current_at = CUTOFF - timedelta(minutes=15)

    previous = build_unified_monitoring_result(
        evaluated_at=previous_at,
        expiration_assessment=assessment_for(
            portfolio,
            previous_at,
        ),
    )

    report = complete_gamma_report(
        portfolio,
        market_data,
        current_at,
    )

    report = replace_gamma_observation(
        report,
        status="BREACH",
        observed=120.0,
        message="Valid measured risk breach.",
    )


    current = build_unified_monitoring_result(
        evaluated_at=current_at,
        expiration_assessment=assessment_for(
            portfolio,
            current_at,
        ),
        risk_report=report,
    )

    assert availability_alert(current) is None
    assert current.completeness.can_resolve(KEY)

    changes = compare_monitoring_snapshots(
        previous,
        current,
    )

    assert any(
        change.alert_key == KEY
        and change.change_type.value == "resolved"
        for change in changes.changes
    )

    assert any(
        alert.metric == "Gross gamma"
        and alert.severity.value == "critical"
        for alert in current.alerts
    )


@pytest.mark.parametrize("status", ("PASS", "WARNING", "BREACH"))
def test_unavailable_observation_prevents_clearance(status):
    portfolio, market_data = make_portfolio("long_call")

    timestamp = CUTOFF - timedelta(minutes=15)

    report = complete_gamma_report(
        portfolio,
        market_data,
        timestamp,
    )

    report = replace_gamma_observation(
        report,
        status=status,
        observed=None,
        message="Observation unavailable.",
    )


    result = build_unified_monitoring_result(
        evaluated_at=timestamp,
        expiration_assessment=assessment_for(
            portfolio,
            timestamp,
        ),
        risk_report=report,
    )

    assert availability_alert(result) is not None
    assert not result.completeness.can_resolve(KEY)

    assert result.completeness.state_for(
        ("greek_exposure", "Gross gamma", "", "")
    ) == EvaluationState.UNAVAILABLE


@pytest.mark.parametrize(
    "reason",
    (
        "Market data unavailable.",
        "Contract timing unavailable.",
        "Modeled expiration cutoff reached.",
    ),
)
def test_explicit_unavailable_reason(reason):
    portfolio, _ = make_portfolio("long_call")

    result = build_unified_monitoring_result(
        evaluated_at=CUTOFF,
        expiration_assessment=assessment_for(
            portfolio,
            CUTOFF,
        ),
        financial_unavailable_reason=reason,
    )

    assert availability_alert(result).message == reason


@pytest.mark.parametrize("reason", ("", " ", "\t"))
def test_empty_reason_rejected(reason):
    portfolio, _ = make_portfolio("long_call")

    with pytest.raises(ValueError):
        build_unified_monitoring_result(
            evaluated_at=CUTOFF,
            expiration_assessment=assessment_for(
                portfolio,
                CUTOFF,
            ),
            financial_unavailable_reason=reason,
        )


@pytest.mark.parametrize("reason", (False, 0, 1, (), {}))
def test_invalid_reason_type(reason):
    portfolio, _ = make_portfolio("long_call")

    with pytest.raises(TypeError):
        build_unified_monitoring_result(
            evaluated_at=CUTOFF,
            expiration_assessment=assessment_for(
                portfolio,
                CUTOFF,
            ),
            financial_unavailable_reason=reason,
        )


def test_conflicting_report_and_reason():
    portfolio, market_data = make_portfolio("long_call")

    timestamp = CUTOFF - timedelta(minutes=15)

    with pytest.raises(ValueError):
        build_unified_monitoring_result(
            evaluated_at=timestamp,
            expiration_assessment=assessment_for(
                portfolio,
                timestamp,
            ),
            risk_report=report_for(
                portfolio,
                market_data,
                timestamp,
            ),
            financial_unavailable_reason="Unavailable.",
        )
