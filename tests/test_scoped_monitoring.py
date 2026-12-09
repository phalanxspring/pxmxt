"""Regression tests for independent scoped monitoring identities."""

from dataclasses import replace
from datetime import timedelta

import pytest

from app.analytics.portfolio import Portfolio
from app.analytics.portfolio_risk_report import (
    GreekExposureLimits,
    UnderlyingGreekLimitConfig,
    RiskCheck,
    build_portfolio_risk_report,
)
from app.monitoring.engine import monitor_portfolio_risk
from app.monitoring.change_detection import (
    compare_monitoring_snapshots,
)
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    AlertChangeType,
)
from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
)


METRICS = (
    "Absolute delta",
    "Absolute gamma",
    "Absolute theta",
    "Absolute vega",
    "Absolute rho",
    "Gross delta",
    "Gross gamma",
    "Gross theta",
    "Gross vega",
    "Gross rho",
)

SCOPES = (
    (None, None),
    ("SPY", None),
    ("QQQ", None),
    ("SPY", "P001"),
    ("SPY", "P002"),
)


def make_check(
    metric="Gross gamma",
    *,
    symbol=None,
    position_id=None,
    status="BREACH",
    observed=120.0,
    limit=100.0,
):
    return RiskCheck(
        metric=metric,
        status=status,
        observed=observed,
        limit=limit,
        unit="test units",
        message="Test risk condition.",
        underlying_symbol=symbol,
        position_id=position_id,
    )


def make_report(*checks, evaluated_at=None):
    if evaluated_at is None:
        evaluated_at = CUTOFF - timedelta(hours=1)

    report = build_portfolio_risk_report(
        Portfolio(positions=()),
        market_data={},
        limits=permissive_limits(),
        evaluated_at=evaluated_at,
    )

    return replace(report, checks=tuple(checks))


def snapshot(*checks, seconds=0):
    timestamp = (
        CUTOFF
        - timedelta(hours=1)
        + timedelta(seconds=seconds)
    )

    return monitor_portfolio_risk(
        make_report(
            *checks,
            evaluated_at=timestamp,
        ),
        evaluated_at=timestamp,
    )


def alert_key(alert):
    return (
        alert.category.value,
        alert.metric,
        alert.underlying_symbol or "",
        alert.position_id or "",
    )


@pytest.mark.parametrize("metric", METRICS)
def test_independent_scope_identities(metric):
    checks = tuple(
        make_check(
            metric,
            symbol=symbol,
            position_id=position_id,
        )
        for symbol, position_id in SCOPES
    )

    result = snapshot(*checks)

    assert result.alert_count == len(SCOPES)
    assert result.critical_count == len(SCOPES)

    expected = {
        (
            AlertCategory.GREEK_EXPOSURE.value,
            metric,
            symbol or "",
            position_id or "",
        )
        for symbol, position_id in SCOPES
    }

    assert {
        alert_key(alert)
        for alert in result.alerts
    } == expected


@pytest.mark.parametrize("metric", METRICS)
@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize(
    "status,severity",
    (
        ("BREACH", AlertSeverity.CRITICAL),
        ("WARNING", AlertSeverity.WARNING),
        ("PASS", None),
    ),
)
def test_scoped_severity(metric, scope, status, severity):
    symbol, position_id = scope

    check = make_check(
        metric,
        symbol=symbol,
        position_id=position_id,
        status=status,
    )

    result = snapshot(check)

    if severity is None:
        assert result.alert_count == 0
        return

    assert result.alert_count == 1

    alert = result.alerts[0]

    assert alert.severity == severity
    assert alert.category == AlertCategory.GREEK_EXPOSURE
    assert alert.underlying_symbol == symbol
    assert alert.position_id == position_id
    assert alert.metric == metric
    assert alert.created_at == result.evaluated_at


@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize(
    "status",
    ("PASS", "WARNING", "BREACH"),
)
def test_duplicate_scope_identity_rejected(scope, status):
    symbol, position_id = scope

    check = make_check(
        symbol=symbol,
        position_id=position_id,
        status=status,
    )

    with pytest.raises(
        ValueError,
        match="Duplicate risk-check identity",
    ):
        snapshot(check, check)


@pytest.mark.parametrize("metric", METRICS)
def test_independent_scope_changes(metric):
    previous = snapshot(
        make_check(metric, observed=150.0),
        make_check(
            metric,
            symbol="SPY",
            observed=150.0,
        ),
        make_check(
            metric,
            symbol="QQQ",
            observed=150.0,
        ),
        make_check(
            metric,
            symbol="SPY",
            position_id="P001",
            observed=150.0,
        ),
    )

    current = snapshot(
        make_check(metric, observed=150.0),
        make_check(
            metric,
            symbol="SPY",
            observed=200.0,
        ),
        make_check(
            metric,
            symbol="QQQ",
            observed=125.0,
        ),
        make_check(
            metric,
            symbol="SPY",
            position_id="P001",
            status="PASS",
            observed=50.0,
        ),
        make_check(
            metric,
            symbol="SPY",
            position_id="P002",
            observed=175.0,
        ),
        seconds=1,
    )

    changes = compare_monitoring_snapshots(
        previous,
        current,
    )

    assert changes.change_count == 4
    assert changes.new_count == 1
    assert changes.worsened_count == 1
    assert changes.improved_count == 1
    assert changes.resolved_count == 1

    indexed = {
        change.alert_key[2:]: change.change_type
        for change in changes.changes
    }

    assert indexed == {
        ("SPY", ""): AlertChangeType.WORSENED,
        ("QQQ", ""): AlertChangeType.IMPROVED,
        ("SPY", "P001"): AlertChangeType.RESOLVED,
        ("SPY", "P002"): AlertChangeType.NEW,
    }


@pytest.mark.parametrize("metric", METRICS)
def test_deterministic_scope_order(metric):
    checks = tuple(
        make_check(
            metric,
            symbol=symbol,
            position_id=position_id,
        )
        for symbol, position_id in SCOPES
    )

    forward = snapshot(*checks)
    backward = snapshot(*reversed(checks))

    assert [
        alert_key(alert)
        for alert in forward.alerts
    ] == [
        alert_key(alert)
        for alert in backward.alerts
    ]


def test_scope_message_contains_identifiers():
    result = snapshot(
        make_check(
            symbol="SPY",
            position_id="P001",
        )
    )

    assert "[underlying=SPY, position=P001]" in (
        result.alerts[0].message
    )


def test_unavailable_scoped_exposure():
    result = snapshot(
        make_check(
            symbol="SPY",
            observed=None,
        )
    )

    alert = result.alerts[0]

    assert alert.observed_value is None
    assert alert.severity == AlertSeverity.CRITICAL
    assert alert.underlying_symbol == "SPY"


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", range(8))
def test_fractional_underlying_monitoring(strategy, dte):
    portfolio, market_data = make_portfolio(strategy)

    timestamp = (
        CUTOFF
        - timedelta(days=dte, minutes=30)
    )

    configuration = GreekExposureLimits(
        max_gross_delta=0.0,
        max_gross_gamma=0.0,
        max_gross_theta=0.0,
        max_gross_vega=0.0,
        max_gross_rho=0.0,
    )

    limits = permissive_limits(
        underlying_greek_limits=(
            UnderlyingGreekLimitConfig(
                underlying_symbol="SPY",
                limits=configuration,
            ),
        ),
    )

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=limits,
        evaluated_at=timestamp,
    )

    scoped_checks = {
        check.metric: check
        for check in report.checks
        if check.underlying_symbol == "SPY"
    }

    assert set(scoped_checks) == {
        metric
        for metric in METRICS
        if metric.startswith("Gross ")
    }

    result = monitor_portfolio_risk(
        report,
        evaluated_at=timestamp,
    )

    scoped_alerts = {
        alert.metric: alert
        for alert in result.alerts
        if alert.underlying_symbol == "SPY"
    }

    expected = {
        metric
        for metric, check in scoped_checks.items()
        if check.status != "PASS"
    }

    assert set(scoped_alerts) == expected

    assert "Gross gamma" in scoped_alerts

    for metric, alert in scoped_alerts.items():
        check = scoped_checks[metric]

        assert alert.position_id is None
        assert alert.category == AlertCategory.GREEK_EXPOSURE
        assert alert.severity == AlertSeverity.CRITICAL
        assert alert.observed_value == check.observed
        assert alert.threshold_value == 0.0
        assert alert.created_at == timestamp


def test_disabled_underlying_limits():
    portfolio, market_data = make_portfolio("long_call")

    limits = permissive_limits(
        default_underlying_greek_limits=(
            GreekExposureLimits(max_gross_gamma=0.0)
        ),
        underlying_greek_limits=(
            UnderlyingGreekLimitConfig(
                underlying_symbol="SPY",
                limits=GreekExposureLimits(),
            ),
        ),
    )

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=limits,
        evaluated_at=CUTOFF - timedelta(minutes=30),
    )

    assert not any(
        check.underlying_symbol == "SPY"
        for check in report.checks
    )

    result = monitor_portfolio_risk(report)

    assert not any(
        alert.underlying_symbol == "SPY"
        for alert in result.alerts
    )

@pytest.mark.parametrize(
    "seconds",
    (0, 1, 0.000001),
)
def test_scoped_snapshot_timestamp_alignment(seconds):
    timestamp = (
        CUTOFF
        - timedelta(hours=1)
        + timedelta(seconds=seconds)
    )

    check = make_check(
        symbol="SPY",
        position_id="P001",
    )

    report = make_report(
        check,
        evaluated_at=timestamp,
    )

    result = snapshot(check, seconds=seconds)

    assert report.evaluated_at == timestamp
    assert report.greek_breakdown.evaluated_at == timestamp
    assert result.evaluated_at == timestamp
    assert result.alert_count == 1
    assert result.alerts[0].created_at == timestamp
    assert result.alerts[0].underlying_symbol == "SPY"
    assert result.alerts[0].position_id == "P001"
