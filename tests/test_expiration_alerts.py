"""Permanent expiration alert regression."""

from dataclasses import replace
from datetime import date, timedelta
from itertools import product
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from app.analytics.portfolio import OptionLeg, Portfolio
from app.analytics.portfolio_expiration import (
    ExpirationStatus,
    ExpirationThresholds,
    assess_portfolio_expiration,
)
from app.data.product_policy import ProductPolicyError
from app.expiration_time import ExpirationTimeError
from app.market_calendar import MarketCalendarError
from app.monitoring.expiration import generate_expiration_alerts
from app.monitoring.change_detection import (
    compare_monitoring_snapshots,
)
from app.monitoring.models import (
    AlertCategory,
    AlertChangeType,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)
from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
)
from tests.test_portfolio_expiration_models import (
    STATUSES,
    make_position as make_assessed_position,
    make_portfolio as make_assessment,
)

STATUS = ExpirationStatus
WARNING = AlertSeverity.WARNING
CRITICAL = AlertSeverity.CRITICAL

PROXIMITY = "Expiration proximity"
RECONCILIATION = "Expiration reconciliation required"
UNAVAILABLE = "Expiration timing unavailable"

BOUNDARIES = (
    (172800.0, None, None),
    (86400.000001, None, None),
    (86400.0, PROXIMITY, WARNING),
    (7200.0, PROXIMITY, WARNING),
    (3600.000001, PROXIMITY, WARNING),
    (3600.0, PROXIMITY, CRITICAL),
    (300.0, PROXIMITY, CRITICAL),
    (0.000001, PROXIMITY, CRITICAL),
    (0.0, RECONCILIATION, CRITICAL),
    (-0.000001, RECONCILIATION, CRITICAL),
    (-86400.0, RECONCILIATION, CRITICAL),
)


def evaluate(portfolio, instant, **kwargs):
    assessment = assess_portfolio_expiration(
        portfolio,
        evaluated_at=instant,
        **kwargs,
    )
    return generate_expiration_alerts(assessment)


def alert_key(alert):
    return (
        alert.category.value,
        alert.metric,
        alert.underlying_symbol,
        alert.position_id,
    )


def assert_scope(alert, position, instant):
    assert alert.category is AlertCategory.EXPIRATION
    assert alert.underlying_symbol == position.underlying_symbol
    assert alert.position_id == position.position_id
    assert alert.created_at == instant
    assert UUID(alert.alert_id).version == 4
    assert (
        f"[underlying={position.underlying_symbol}, "
        f"position={position.position_id}]"
    ) in alert.message


def snapshot(alerts, instant):
    # Synthetic snapshots for change-detection testing only.
    # Do not persist these as complete monitoring snapshots.
    alerts = tuple(alerts)

    return PortfolioMonitoringResult(
        evaluated_at=instant,
        alert_count=len(alerts),
        critical_count=sum(
            a.severity is CRITICAL for a in alerts
        ),
        warning_count=sum(
            a.severity is WARNING for a in alerts
        ),
        info_count=sum(
            a.severity is AlertSeverity.INFO for a in alerts
        ),
        alerts=alerts,
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize(
    "remaining,metric,severity",
    BOUNDARIES,
)
def test_strategy_expiration_boundaries(
    strategy, remaining, metric, severity
):
    portfolio, _ = make_portfolio(strategy)
    instant = CUTOFF - timedelta(seconds=remaining)
    alerts = evaluate(portfolio, instant)

    assert isinstance(alerts, tuple)

    if metric is None:
        assert alerts == ()
        return

    assert len(alerts) == 1
    alert = alerts[0]
    position = portfolio.positions[0]

    assert_scope(alert, position, instant)
    assert alert.metric == metric
    assert alert.severity is severity

    if metric == PROXIMITY:
        assert alert.observed_value == remaining
        assert alert.threshold_value is None
        assert f"{remaining:.6f}" in alert.message
    else:
        assert alert.observed_value == len(position.legs)
        assert alert.threshold_value == 0.0
        assert "remain unconfirmed" in alert.message


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize("minutes", (30, 120))
def test_zero_to_seven_dte(strategy, dte, minutes):
    portfolio, _ = make_portfolio(strategy)

    instant = CUTOFF - timedelta(
        days=dte,
        minutes=minutes,
    )

    alerts = evaluate(portfolio, instant)

    if dte:
        assert alerts == ()
    else:
        assert len(alerts) == 1
        assert alerts[0].metric == PROXIMITY
        assert alerts[0].observed_value == minutes * 60
        assert alerts[0].severity is (
            CRITICAL if minutes <= 60 else WARNING
        )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", (14, 30, 60, 365))
def test_longer_duration_compatibility(strategy, dte):
    portfolio, _ = make_portfolio(strategy)

    assert evaluate(
        portfolio,
        CUTOFF - timedelta(days=dte),
    ) == ()


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_missing_metadata_alert(strategy):
    portfolio, _ = make_portfolio(strategy)
    position = portfolio.positions[0]

    legacy = replace(
        position,
        legs=tuple(
            replace(leg, contract=None)
            for leg in position.legs
        ),
    )

    alerts = evaluate(
        Portfolio(positions=(legacy,)),
        CUTOFF,
    )

    assert len(alerts) == 1
    alert = alerts[0]

    assert_scope(alert, legacy, CUTOFF)
    assert alert.metric == UNAVAILABLE
    assert alert.severity is CRITICAL
    assert alert.observed_value == len(legacy.legs)
    assert alert.threshold_value == 0.0
    assert "cannot be safely established" in alert.message


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize(
    "error",
    (
        ProductPolicyError,
        ExpirationTimeError,
        MarketCalendarError,
    ),
)
def test_expected_timing_failure(
    strategy, error, monkeypatch
):
    portfolio, _ = make_portfolio(strategy)

    def fail(*args, **kwargs):
        raise error("Internal diagnostic")

    monkeypatch.setattr(
        OptionLeg, "resolve_timing", fail
    )

    alerts = evaluate(portfolio, CUTOFF)

    assert len(alerts) == 1
    assert alerts[0].metric == UNAVAILABLE
    assert alerts[0].severity is CRITICAL
    assert "Internal diagnostic" not in alerts[0].message


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize(
    "expiration",
    (
        date(2026, 12, 25),
        date(2026, 11, 26),
        date(2026, 12, 12),
    ),
)
def test_closed_session_alert(strategy, expiration):
    portfolio, _ = make_portfolio(
        strategy, expiration=expiration
    )

    alerts = evaluate(portfolio, CUTOFF)

    assert len(alerts) == 1
    assert alerts[0].metric == UNAVAILABLE
    assert alerts[0].severity is CRITICAL


@pytest.mark.parametrize(
    "statuses",
    tuple(product(STATUSES, repeat=3)),
)
def test_mixed_leg_alert_independence(statuses):
    position = make_assessed_position(*statuses)
    assessment = make_assessment(position)

    alerts = generate_expiration_alerts(assessment)
    indexed = {a.metric: a for a in alerts}

    expected = set()

    if any(
        status in (
            STATUS.APPROACHING_EXPIRATION,
            STATUS.IMMINENT_EXPIRATION,
        )
        for status in statuses
    ):
        expected.add(PROXIMITY)

    if STATUS.RECONCILIATION_REQUIRED in statuses:
        expected.add(RECONCILIATION)

    if STATUS.TIMING_UNAVAILABLE in statuses:
        expected.add(UNAVAILABLE)

    assert set(indexed) == expected
    assert len(alerts) == len(expected)

    for alert in alerts:
        assert_scope(
            alert, position, assessment.evaluated_at
        )

    if PROXIMITY in indexed:
        alert = indexed[PROXIMITY]

        imminent = (
            STATUS.IMMINENT_EXPIRATION in statuses
        )

        assert alert.severity is (
            CRITICAL if imminent else WARNING
        )
        assert alert.observed_value == (
            1800.0 if imminent else 7200.0
        )

    if RECONCILIATION in indexed:
        assert indexed[RECONCILIATION].observed_value == (
            statuses.count(STATUS.RECONCILIATION_REQUIRED)
        )

    if UNAVAILABLE in indexed:
        assert indexed[UNAVAILABLE].observed_value == (
            statuses.count(STATUS.TIMING_UNAVAILABLE)
        )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize(
    "warning,critical,remaining,metric,severity",
    (
        (0, 0, 1, None, None),
        (0, 0, 0, RECONCILIATION, CRITICAL),
        (60, 10, 61, None, None),
        (60, 10, 60, PROXIMITY, WARNING),
        (60, 10, 10, PROXIMITY, CRITICAL),
        (60, 60, 60, PROXIMITY, CRITICAL),
        (60, 0, 1, PROXIMITY, WARNING),
    ),
)
def test_custom_threshold_alerts(
    strategy, warning, critical,
    remaining, metric, severity,
):
    portfolio, _ = make_portfolio(strategy)

    alerts = evaluate(
        portfolio,
        CUTOFF - timedelta(seconds=remaining),
        thresholds=ExpirationThresholds(
            warning_seconds=warning,
            critical_seconds=critical,
        ),
    )

    if metric is None:
        assert alerts == ()
    else:
        assert len(alerts) == 1
        assert alerts[0].metric == metric
        assert alerts[0].severity is severity


def test_multiple_positions_and_underlyings():
    positions = (
        make_assessed_position(
            STATUS.APPROACHING_EXPIRATION,
            position_id="P001",
            symbol="SPY",
        ),
        make_assessed_position(
            STATUS.IMMINENT_EXPIRATION,
            STATUS.RECONCILIATION_REQUIRED,
            position_id="P002",
            symbol="QQQ",
        ),
        make_assessed_position(
            STATUS.TIMING_UNAVAILABLE,
            position_id="p001",
            symbol="SPY",
        ),
        make_assessed_position(
            STATUS.IMMINENT_EXPIRATION,
            position_id=" P001 ",
            symbol="SPY",
        ),
    )

    first = generate_expiration_alerts(
        make_assessment(*positions)
    )

    second = generate_expiration_alerts(
        make_assessment(*reversed(positions))
    )

    assert len(first) == 5
    assert len({alert_key(a) for a in first}) == 5

    assert [alert_key(a) for a in first] == [
        alert_key(a) for a in second
    ]

    assert first[-1].severity is WARNING

    assert {
        a.position_id for a in first
    } == {"P001", "P002", "p001", " P001 "}

    assert {
        a.alert_id for a in first
    }.isdisjoint(
        a.alert_id for a in second
    )


@pytest.mark.parametrize(
    "zone",
    (
        "Pacific/Honolulu",
        "America/New_York",
        "Europe/London",
        "Asia/Tokyo",
    ),
)
def test_timestamp_normalization(zone):
    portfolio, _ = make_portfolio("long_call")

    instant = CUTOFF - timedelta(seconds=300)

    alerts = evaluate(
        portfolio,
        instant.astimezone(ZoneInfo(zone)),
    )

    assert len(alerts) == 1
    assert alerts[0].created_at == instant
    assert alerts[0].created_at.tzinfo is instant.tzinfo


@pytest.mark.parametrize(
    "value",
    (None, True, 1, "invalid", [], (), {}),
)
def test_invalid_assessment(value):
    with pytest.raises(TypeError):
        generate_expiration_alerts(value)


def test_empty_assessment():
    assert generate_expiration_alerts(
        make_assessment()
    ) == ()


def test_empty_actual_portfolio():
    assert evaluate(
        Portfolio(positions=()),
        CUTOFF,
    ) == ()


@pytest.mark.parametrize(
    "metric,previous,current,expected",
    (
        (PROXIMITY, 600.0, 300.0,
         AlertChangeType.WORSENED),
        (PROXIMITY, 300.0, 600.0,
         AlertChangeType.IMPROVED),
        (PROXIMITY, 0.000002, 0.000001,
         AlertChangeType.WORSENED),
        (PROXIMITY, 0.000001, 0.000002,
         AlertChangeType.IMPROVED),
        (RECONCILIATION, 1.0, 2.0,
         AlertChangeType.WORSENED),
        (RECONCILIATION, 2.0, 1.0,
         AlertChangeType.IMPROVED),
        (UNAVAILABLE, 1.0, 2.0,
         AlertChangeType.WORSENED),
        (UNAVAILABLE, 2.0, 1.0,
         AlertChangeType.IMPROVED),
    ),
)
def test_expiration_metric_direction(
    metric, previous, current, expected
):
    later = CUTOFF + timedelta(seconds=1)

    old = PortfolioAlert(
        alert_id="previous",
        category=AlertCategory.EXPIRATION,
        severity=CRITICAL,
        metric=metric,
        message="Synthetic expiration condition.",
        observed_value=previous,
        underlying_symbol="SPY",
        position_id="P001",
        created_at=CUTOFF,
    )

    new = replace(
        old,
        alert_id="current",
        observed_value=current,
        created_at=later,
    )

    result = compare_monitoring_snapshots(
        snapshot((old,), CUTOFF),
        snapshot((new,), later),
    )

    assert result.change_count == 1
    assert result.changes[0].change_type is expected
    assert result.changes[0].alert_key == alert_key(old)


@pytest.mark.parametrize(
    "previous,current,expected",
    (
        (WARNING, CRITICAL, AlertChangeType.WORSENED),
        (CRITICAL, WARNING, AlertChangeType.IMPROVED),
    ),
)
def test_severity_precedes_numerical_direction(
    previous, current, expected
):
    later = CUTOFF + timedelta(seconds=1)

    old = PortfolioAlert(
        alert_id="previous",
        category=AlertCategory.EXPIRATION,
        severity=previous,
        metric=PROXIMITY,
        message="Synthetic proximity condition.",
        observed_value=300.0,
        underlying_symbol="SPY",
        position_id="P001",
        created_at=CUTOFF,
    )

    new = replace(
        old,
        alert_id="current",
        severity=current,
        observed_value=(
            600.0 if current is CRITICAL else 100.0
        ),
        created_at=later,
    )

    result = compare_monitoring_snapshots(
        snapshot((old,), CUTOFF),
        snapshot((new,), later),
    )

    assert result.change_count == 1
    assert result.changes[0].change_type is expected


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_actual_expiration_countdown(strategy):
    portfolio, _ = make_portfolio(strategy)

    first = CUTOFF - timedelta(seconds=600)
    second = CUTOFF - timedelta(seconds=300)

    previous = evaluate(portfolio, first)
    current = evaluate(portfolio, second)

    result = compare_monitoring_snapshots(
        snapshot(previous, first),
        snapshot(current, second),
    )

    assert result.change_count == 1
    assert result.worsened_count == 1
    assert result.changes[0].alert_key[1] == PROXIMITY


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_actual_warning_to_critical(strategy):
    portfolio, _ = make_portfolio(strategy)

    first = CUTOFF - timedelta(seconds=3601)
    second = CUTOFF - timedelta(seconds=3600)

    result = compare_monitoring_snapshots(
        snapshot(evaluate(portfolio, first), first),
        snapshot(evaluate(portfolio, second), second),
    )

    assert result.change_count == 1
    assert result.worsened_count == 1


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_reconciliation_alert_persists_after_cutoff(strategy):
    portfolio, _ = make_portfolio(strategy)

    later = CUTOFF + timedelta(days=7)

    previous = evaluate(portfolio, CUTOFF)
    current = evaluate(portfolio, later)

    assert len(previous) == len(current) == 1
    assert previous[0].metric == RECONCILIATION
    assert current[0].metric == RECONCILIATION
    assert "remain unconfirmed" in current[0].message

    result = compare_monitoring_snapshots(
        snapshot(previous, CUTOFF),
        snapshot(current, later),
    )

    assert result.change_count == 0
    assert result.resolved_count == 0


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_cutoff_requires_new_reconciliation_alert(strategy):
    portfolio, _ = make_portfolio(strategy)

    first = CUTOFF - timedelta(microseconds=1)

    previous = evaluate(portfolio, first)
    current = evaluate(portfolio, CUTOFF)

    assert previous[0].metric == PROXIMITY
    assert current[0].metric == RECONCILIATION

    result = compare_monitoring_snapshots(
        snapshot(previous, first),
        snapshot(current, CUTOFF),
    )

    assert result.change_count == 2
    assert result.new_count == 1
    assert result.resolved_count == 1

    indexed = {
        change.alert_key[1]: change.change_type
        for change in result.changes
    }

    assert indexed == {
        PROXIMITY: AlertChangeType.RESOLVED,
        RECONCILIATION: AlertChangeType.NEW,
    }

    # Resolution of the proximity metric does not
    # establish closure of the underlying position.
    assert "remain unconfirmed" in current[0].message
