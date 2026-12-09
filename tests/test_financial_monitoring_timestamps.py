"""Financial monitoring timestamp consistency regression."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.analytics.portfolio_risk_report import (
    build_portfolio_risk_report,
)
from app.monitoring import engine
from app.monitoring.engine import monitor_portfolio_risk

from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
)
from tests.test_monitoring_timestamps import (
    INVALID,
    ZONES,
    assert_utc,
    fold_pair,
)


UTC = timezone.utc

MICROSECOND = timedelta(microseconds=1)

INVALID_EXPLICIT = tuple(
    value for value in INVALID
    if value is not None
)

MISMATCH_OFFSETS = (
    -timedelta(days=1),
    -timedelta(seconds=1),
    -MICROSECOND,
    MICROSECOND,
    timedelta(seconds=1),
    timedelta(days=1),
)


@pytest.fixture(
    scope="module",
    params=tuple(STRATEGIES),
)
def strategy(request):
    return request.param


@pytest.fixture(
    scope="module",
    params=tuple(range(8)),
)
def dte(request):
    return request.param


@pytest.fixture(scope="module")
def fractional_report(strategy, dte):
    portfolio, market_data = make_portfolio(strategy)

    timestamp = CUTOFF - timedelta(
        days=dte,
        minutes=30,
    )

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=permissive_limits(
            max_gross_gamma=0.0,
        ),
        evaluated_at=timestamp,
    )

    assert report.evaluated_at == timestamp
    assert report.evaluated_at.tzinfo is UTC

    return report


@pytest.fixture(scope="module")
def legacy_report(strategy, dte):
    portfolio, market_data = make_portfolio(strategy)

    timestamp = CUTOFF - timedelta(
        days=dte,
        minutes=30,
    )

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=permissive_limits(
            max_gross_gamma=0.0,
        ),
        valuation_date=(
            portfolio.positions[0].legs[0].expiration
            - timedelta(days=max(1, dte))
        ),
    )

    assert report.evaluated_at is None

    return report, timestamp


def alert_payload(alert):
    return (
        alert.category,
        alert.severity,
        alert.metric,
        alert.message,
        alert.observed_value,
        alert.threshold_value,
        alert.underlying_symbol,
        alert.position_id,
    )


def assert_result_timestamp(result, timestamp):
    assert_utc(result.evaluated_at, timestamp)

    assert result.alert_count == len(result.alerts)
    assert result.alert_count > 0

    for alert in result.alerts:
        assert_utc(alert.created_at, timestamp)


def assert_same_alerts(first, second):
    assert first.alert_count == second.alert_count
    assert first.critical_count == second.critical_count
    assert first.warning_count == second.warning_count
    assert first.info_count == second.info_count

    assert tuple(
        alert_payload(alert)
        for alert in first.alerts
    ) == tuple(
        alert_payload(alert)
        for alert in second.alerts
    )


def test_report_timestamp_inheritance(fractional_report):
    result = monitor_portfolio_risk(fractional_report)

    assert_result_timestamp(
        result,
        fractional_report.evaluated_at,
    )


@pytest.mark.parametrize("zone", ZONES)
def test_equivalent_timezone_alignment(
    fractional_report,
    zone,
):
    timestamp = fractional_report.evaluated_at

    inherited = monitor_portfolio_risk(
        fractional_report
    )

    explicit = monitor_portfolio_risk(
        fractional_report,
        evaluated_at=timestamp.astimezone(zone),
    )

    assert_result_timestamp(explicit, timestamp)
    assert_same_alerts(inherited, explicit)


@pytest.mark.parametrize("offset", MISMATCH_OFFSETS)
def test_mismatched_timestamp_rejected(
    fractional_report,
    offset,
):
    timestamp = (
        fractional_report.evaluated_at + offset
    )

    with pytest.raises(
        ValueError,
        match="Monitoring timestamp does not match",
    ):
        monitor_portfolio_risk(
            fractional_report,
            evaluated_at=timestamp,
        )


@pytest.mark.parametrize("value", INVALID_EXPLICIT)
def test_invalid_explicit_timestamp_rejected(
    fractional_report,
    value,
):
    with pytest.raises(ValueError, match="evaluated_at"):
        monitor_portfolio_risk(
            fractional_report,
            evaluated_at=value,
        )


@pytest.mark.parametrize("zone", ZONES)
def test_legacy_explicit_timestamp(
    legacy_report,
    zone,
):
    report, timestamp = legacy_report

    baseline = monitor_portfolio_risk(
        report,
        evaluated_at=timestamp,
    )

    result = monitor_portfolio_risk(
        report,
        evaluated_at=timestamp.astimezone(zone),
    )

    assert_result_timestamp(result, timestamp)
    assert_same_alerts(baseline, result)


@pytest.mark.parametrize("value", INVALID_EXPLICIT)
def test_legacy_invalid_timestamp_rejected(
    legacy_report,
    value,
):
    report, _ = legacy_report

    with pytest.raises(ValueError, match="evaluated_at"):
        monitor_portfolio_risk(
            report,
            evaluated_at=value,
        )


def test_legacy_default_timestamp(
    legacy_report,
    monkeypatch,
):
    report, timestamp = legacy_report

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            assert tz is UTC
            return timestamp

    monkeypatch.setattr(
        engine,
        "datetime",
        FixedClock,
    )

    result = monitor_portfolio_risk(report)

    assert_result_timestamp(result, timestamp)


def test_fractional_report_does_not_use_wall_clock(
    fractional_report,
    monkeypatch,
):
    class ForbiddenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            raise AssertionError(
                "Fractional report used wall-clock time"
            )

    monkeypatch.setattr(
        engine,
        "datetime",
        ForbiddenClock,
    )

    result = monitor_portfolio_risk(
        fractional_report
    )

    assert_result_timestamp(
        result,
        fractional_report.evaluated_at,
    )


@pytest.mark.parametrize("zone", ZONES)
def test_fractional_report_timezone_provenance(
    strategy,
    dte,
    fractional_report,
    zone,
):
    portfolio, market_data = make_portfolio(strategy)

    timestamp = fractional_report.evaluated_at

    local_report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=permissive_limits(
            max_gross_gamma=0.0,
        ),
        evaluated_at=timestamp.astimezone(zone),
    )

    assert_utc(
        local_report.evaluated_at,
        timestamp,
    )

    assert (
        local_report.portfolio_greeks
        == fractional_report.portfolio_greeks
    )

    assert (
        local_report.portfolio_fingerprint
        == fractional_report.portfolio_fingerprint
    )

    baseline = monitor_portfolio_risk(
        fractional_report
    )

    result = monitor_portfolio_risk(local_report)

    assert_result_timestamp(result, timestamp)
    assert_same_alerts(baseline, result)


@pytest.mark.parametrize(
    "strategy_name",
    tuple(STRATEGIES),
)
def test_dst_fold_financial_timestamp_alignment(
    strategy_name,
):
    portfolio, market_data = make_portfolio(
        strategy_name
    )

    first, second = fold_pair()

    first_utc = first.astimezone(UTC)
    second_utc = second.astimezone(UTC)

    assert second_utc - first_utc == timedelta(hours=1)

    limits = permissive_limits(
        max_gross_gamma=0.0,
    )

    first_report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=limits,
        evaluated_at=first,
    )

    second_report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=limits,
        evaluated_at=second,
    )

    assert_utc(
        first_report.evaluated_at,
        first_utc,
    )

    assert_utc(
        second_report.evaluated_at,
        second_utc,
    )

    first_result = monitor_portfolio_risk(
        first_report,
        evaluated_at=first,
    )

    second_result = monitor_portfolio_risk(
        second_report,
        evaluated_at=second,
    )

    assert_result_timestamp(
        first_result,
        first_utc,
    )

    assert_result_timestamp(
        second_result,
        second_utc,
    )

    with pytest.raises(
        ValueError,
        match="Monitoring timestamp does not match",
    ):
        monitor_portfolio_risk(
            first_report,
            evaluated_at=second,
        )

    with pytest.raises(
        ValueError,
        match="Monitoring timestamp does not match",
    ):
        monitor_portfolio_risk(
            second_report,
            evaluated_at=first,
        )


def test_explicit_none_inherits_report_timestamp(
    fractional_report,
):
    result = monitor_portfolio_risk(
        fractional_report,
        evaluated_at=None,
    )

    assert_result_timestamp(
        result,
        fractional_report.evaluated_at,
    )
