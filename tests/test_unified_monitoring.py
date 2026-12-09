"""Permanent unified financial and expiration monitoring tests."""

from dataclasses import replace
from datetime import timedelta, timezone

import pytest

from app.analytics.portfolio_expiration import (
    assess_portfolio_expiration,
    PortfolioExpirationAssessment,
)
from app.analytics.portfolio_risk_report import (
    build_portfolio_risk_report,
    GreekExposureLimits,
    RiskCheck,
)
from app.monitoring.completeness import EvaluationState
from app.monitoring.models import AlertCategory
from app.monitoring.orchestration import (
    build_unified_monitoring_result,
)
from app.monitoring.change_detection import (
    compare_monitoring_snapshots,
)

from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    EXPIRATION,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
)


def identity(alert):
    return (
        alert.category.value,
        alert.metric,
        alert.underlying_symbol or "",
        alert.position_id or "",
    )


def expiration_key(position, metric):
    return (
        "expiration",
        metric,
        position.underlying_symbol,
        position.position_id,
    )


def assessment_for(portfolio, timestamp):
    return assess_portfolio_expiration(
        portfolio,
        evaluated_at=timestamp,
    )


def report_for(portfolio, market_data, timestamp):
    return build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        evaluated_at=timestamp,
        limits=permissive_limits(),
    )


def combine(assessment, report=None):
    return build_unified_monitoring_result(
        evaluated_at=assessment.evaluated_at,
        expiration_assessment=assessment,
        risk_report=report,
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", range(8))
def test_all_strategies_and_calendar_dte(strategy, dte):
    portfolio, market_data = make_portfolio(strategy)

    timestamp = (
        CUTOFF
        - timedelta(days=dte, minutes=15)
    )

    assessment = assessment_for(portfolio, timestamp)
    report = report_for(portfolio, market_data, timestamp)

    result = combine(assessment, report)

    assert result.evaluated_at == timestamp
    assert result.completeness is not None
    assert result.completeness.evaluated_at == timestamp

    keys = [identity(alert) for alert in result.alerts]

    assert len(keys) == len(set(keys))

    assert all(
        alert.created_at == timestamp
        for alert in result.alerts
    )

    assert result.alert_count == len(result.alerts)

    position = assessment.positions[0]

    timing_key = expiration_key(
        position,
        "Expiration timing unavailable",
    )

    assert result.completeness.can_resolve(timing_key)

    reconciliation_key = expiration_key(
        position,
        "Expiration reconciliation required",
    )

    assert not result.completeness.can_resolve(
        reconciliation_key
    )

    assert all(
        alert.category != AlertCategory.EXPIRATION
        or alert.metric != "Expiration reconciliation required"
        for alert in result.alerts
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("offset", (0, 1, 60, 3600, 86400))
def test_cutoff_without_financial_report(strategy, offset):
    portfolio, _ = make_portfolio(strategy)

    timestamp = CUTOFF + timedelta(seconds=offset)

    assessment = assessment_for(portfolio, timestamp)
    result = combine(assessment)

    position = assessment.positions[0]

    key = expiration_key(
        position,
        "Expiration reconciliation required",
    )

    alerts = {
        identity(alert): alert
        for alert in result.alerts
    }

    assert key in alerts
    assert alerts[key].severity.value == "critical"

    assert alerts[key].observed_value == len(
        portfolio.positions[0].legs
    )

    assert result.completeness.was_evaluated(key)
    assert not result.completeness.can_resolve(key)

    financial_key = (
        "greek_exposure",
        "Gross gamma",
        position.underlying_symbol,
        position.position_id,
    )

    assert result.completeness.state_for(
        financial_key
    ) == EvaluationState.NOT_EVALUATED

    assert not result.completeness.can_resolve(
        financial_key
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_missing_contract_metadata(strategy):
    portfolio, _ = make_portfolio(strategy)

    position = portfolio.positions[0]

    legs = (
        replace(position.legs[0], contract=None),
        *position.legs[1:],
    )

    portfolio = replace(
        portfolio,
        positions=(replace(position, legs=legs),),
    )

    assessment = assessment_for(
        portfolio,
        CUTOFF - timedelta(minutes=15),
    )

    result = combine(assessment)

    assessed_position = assessment.positions[0]

    assert assessed_position.unavailable_leg_count == 1

    for metric in (
        "Expiration proximity",
        "Expiration reconciliation required",
    ):
        key = expiration_key(assessed_position, metric)

        assert result.completeness.state_for(
            key
        ) == EvaluationState.UNAVAILABLE

        assert not result.completeness.can_resolve(key)

    timing_key = expiration_key(
        assessed_position,
        "Expiration timing unavailable",
    )

    alerts = {
        identity(alert): alert
        for alert in result.alerts
    }

    assert alerts[timing_key].observed_value == 1
    assert result.completeness.was_evaluated(timing_key)
    assert not result.completeness.can_resolve(timing_key)


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_proximity_transitions_to_reconciliation(strategy):
    portfolio, _ = make_portfolio(strategy)

    previous = combine(
        assessment_for(
            portfolio,
            CUTOFF - timedelta(microseconds=1),
        )
    )

    current = combine(
        assessment_for(portfolio, CUTOFF)
    )

    changes = compare_monitoring_snapshots(
        previous,
        current,
    )

    observed = {
        (change.change_type.value, change.alert_key[1])
        for change in changes.changes
    }

    assert (
        "resolved",
        "Expiration proximity",
    ) in observed

    assert (
        "new",
        "Expiration reconciliation required",
    ) in observed


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_absent_position_does_not_clear_reconciliation(strategy):
    portfolio, _ = make_portfolio(strategy)

    previous = combine(
        assessment_for(portfolio, CUTOFF)
    )

    empty = PortfolioExpirationAssessment(
        evaluated_at=CUTOFF + timedelta(seconds=1),
        positions=(),
    )

    current = combine(empty)

    changes = compare_monitoring_snapshots(
        previous,
        current,
    )

    assert changes.resolved_count == 0


@pytest.mark.parametrize(
    "status,observed,expected_state,cleared",
    (
        ("PASS", 0.0, EvaluationState.EVALUATED, True),
        ("PASS", 1.0, EvaluationState.EVALUATED, True),
        ("PASS", None, EvaluationState.UNAVAILABLE, False),
        ("WARNING", 90.0, EvaluationState.EVALUATED, False),
        ("BREACH", 120.0, EvaluationState.EVALUATED, False),
        ("BREACH", None, EvaluationState.UNAVAILABLE, False),
    ),
)
@pytest.mark.parametrize(
    "symbol,position_id",
    (
        (None, None),
        ("SPY", None),
        ("SPY", "P001"),
    ),
)
def test_financial_evidence(
    status,
    observed,
    expected_state,
    cleared,
    symbol,
    position_id,
):
    portfolio, market_data = make_portfolio("long_call")

    timestamp = CUTOFF - timedelta(minutes=15)

    assessment = assessment_for(portfolio, timestamp)

    if position_id is not None:
        position_id = portfolio.positions[0].position_id

    if position_id is not None:
        limits = permissive_limits(
            default_position_greek_limits=GreekExposureLimits(
                max_gross_gamma=100.0,
            ),
        )
    elif symbol is not None:
        limits = permissive_limits(
            default_underlying_greek_limits=GreekExposureLimits(
                max_gross_gamma=100.0,
            ),
        )
    else:
        limits = permissive_limits(max_gross_gamma=100.0)

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        evaluated_at=timestamp,
        limits=limits,
    )

    check = RiskCheck(
        metric="Gross gamma",
        status=status,
        observed=observed,
        limit=100.0,
        unit="Greek units",
        message="Regression risk check.",
        underlying_symbol=symbol,
        position_id=position_id,
    )

    assert check.identity in report.check_manifest.expected_identities

    report = replace(
        report,
        checks=tuple(
            check if existing.identity == check.identity else existing
            for existing in report.checks
        ),
    )

    assert report.has_complete_check_coverage

    result = combine(assessment, report)

    key = (
        "greek_exposure",
        "Gross gamma",
        symbol or "",
        position_id or "",
    )

    assert result.completeness.state_for(key) == expected_state
    assert result.completeness.can_resolve(key) == cleared

    financial_alerts = [
        alert
        for alert in result.alerts
        if identity(alert) == key
    ]

    assert len(financial_alerts) == (
        0 if status == "PASS" else 1
    )


@pytest.mark.parametrize(
    "offset",
    (-3600, -1, 1, 3600),
)
def test_mismatched_assessment_timestamp(offset):
    portfolio, _ = make_portfolio("long_call")

    assessment = assessment_for(
        portfolio,
        CUTOFF,
    )

    with pytest.raises(ValueError):
        build_unified_monitoring_result(
            evaluated_at=CUTOFF + timedelta(seconds=offset),
            expiration_assessment=assessment,
        )


def test_utc_normalization():
    portfolio, _ = make_portfolio("long_call")

    assessment = assessment_for(portfolio, CUTOFF)

    timestamp = CUTOFF.astimezone(
        timezone(timedelta(hours=-10))
    )

    result = build_unified_monitoring_result(
        evaluated_at=timestamp,
        expiration_assessment=assessment,
    )

    assert result.evaluated_at == CUTOFF
    assert result.evaluated_at.tzinfo == timezone.utc


def test_naive_timestamp_rejected():
    portfolio, _ = make_portfolio("long_call")

    assessment = assessment_for(portfolio, CUTOFF)

    with pytest.raises(ValueError):
        build_unified_monitoring_result(
            evaluated_at=CUTOFF.replace(tzinfo=None),
            expiration_assessment=assessment,
        )
