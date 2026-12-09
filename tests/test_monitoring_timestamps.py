"""Canonical UTC and monitoring timestamp regression."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo

import pytest

from app.monitoring.time import normalize_utc_timestamp
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    AlertLifecycleStatus,
    PortfolioAlert,
    PortfolioMonitoringResult,
    PortfolioChangeReport,
    PortfolioAlertLifecycle,
)
from app.monitoring.completeness import MonitoringCompleteness
from app.monitoring.change_detection import compare_monitoring_snapshots


UTC = timezone.utc

T0 = datetime(
    2026, 12, 11, 20, 0, 0, 123456,
    tzinfo=UTC,
)

MICROSECOND = timedelta(microseconds=1)

KEY = (
    "greek_exposure",
    "Gross gamma",
    "SPY",
    "P001",
)

ZONES = (
    UTC,
    ZoneInfo("America/New_York"),
    ZoneInfo("Pacific/Honolulu"),
    ZoneInfo("Asia/Tokyo"),
    ZoneInfo("Europe/London"),
    ZoneInfo("Australia/Sydney"),
    timezone(timedelta(hours=5, minutes=30)),
    timezone(timedelta(hours=5, minutes=45)),
    timezone(-timedelta(hours=3, minutes=30)),
    timezone(timedelta(hours=14)),
    timezone(-timedelta(hours=12)),
)

INSTANTS = (
    T0,
    T0 - MICROSECOND,
    T0 + MICROSECOND,
    datetime(2026, 1, 1, tzinfo=UTC),
    datetime(2026, 7, 1, tzinfo=UTC),
    datetime(2026, 3, 8, 7, tzinfo=UTC),
    datetime(2026, 11, 1, 6, tzinfo=UTC),
)


class MissingOffset(tzinfo):
    def utcoffset(self, dt):
        return None


class InvalidOffset(tzinfo):
    def utcoffset(self, dt):
        return timedelta(hours=25)


class InvalidOffsetType(tzinfo):
    def utcoffset(self, dt):
        return "invalid"


INVALID = (
    None,
    False,
    True,
    0,
    1.5,
    "2026-12-11T20:00:00Z",
    T0.replace(tzinfo=None),
    T0.replace(tzinfo=MissingOffset()),
    T0.replace(tzinfo=InvalidOffset()),
    T0.replace(tzinfo=InvalidOffsetType()),
    datetime.min.replace(
        tzinfo=timezone(timedelta(hours=1))
    ),
    datetime.max.replace(
        tzinfo=timezone(-timedelta(hours=1))
    ),
)


def make_alert(timestamp=T0):
    return PortfolioAlert(
        alert_id="timestamp-regression",
        category=AlertCategory.GREEK_EXPOSURE,
        severity=AlertSeverity.WARNING,
        metric=KEY[1],
        message="Timestamp regression",
        underlying_symbol=KEY[2],
        position_id=KEY[3],
        created_at=timestamp,
    )


def make_snapshot(timestamp=T0, alerts=(), completeness=None):
    return PortfolioMonitoringResult(
        evaluated_at=timestamp,
        alert_count=len(alerts),
        critical_count=sum(
            alert.severity == AlertSeverity.CRITICAL
            for alert in alerts
        ),
        warning_count=sum(
            alert.severity == AlertSeverity.WARNING
            for alert in alerts
        ),
        info_count=sum(
            alert.severity == AlertSeverity.INFO
            for alert in alerts
        ),
        alerts=alerts,
        completeness=completeness,
    )


def make_report(previous=T0, current=T0 + MICROSECOND):
    return PortfolioChangeReport(
        previous_evaluated_at=previous,
        current_evaluated_at=current,
        change_count=0,
        new_count=0,
        worsened_count=0,
        improved_count=0,
        resolved_count=0,
        changes=(),
    )


def make_lifecycle(**overrides):
    values = {
        "id": 1,
        "alert_key": KEY,
        "status": AlertLifecycleStatus.RESOLVED,
        "first_seen_at": T0,
        "last_seen_at": T0 + timedelta(seconds=1),
        "acknowledged_at": T0 + timedelta(seconds=2),
        "acknowledged_by": "regression",
        "resolved_at": T0 + timedelta(seconds=3),
    }

    values.update(overrides)

    return PortfolioAlertLifecycle(**values)


def assert_utc(actual, expected):
    assert actual == expected
    assert actual.tzinfo is UTC
    assert actual.microsecond == expected.microsecond


@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("instant", INSTANTS)
def test_normalization_preserves_instant(zone, instant):
    local = instant.astimezone(zone)

    actual = normalize_utc_timestamp(local)

    assert_utc(actual, instant)

    assert normalize_utc_timestamp(actual) == actual


@pytest.mark.parametrize("value", INVALID)
def test_invalid_timestamp_rejected(value):
    with pytest.raises(ValueError, match="test_timestamp"):
        normalize_utc_timestamp(
            value,
            field_name="test_timestamp",
        )


@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("instant", INSTANTS)
def test_alert_creation_timestamp(zone, instant):
    alert = make_alert(instant.astimezone(zone))

    assert_utc(alert.created_at, instant)


@pytest.mark.parametrize("value", INVALID)
def test_invalid_alert_creation_timestamp(value):
    with pytest.raises(ValueError, match="created_at"):
        make_alert(value)


def test_legacy_alert_default_timestamp():
    alert = PortfolioAlert(
        alert_id="legacy",
        category=AlertCategory.RISK_LIMIT,
        severity=AlertSeverity.INFO,
        metric="Legacy",
        message="Legacy alert",
    )

    assert_utc(
        alert.created_at,
        datetime.min.replace(tzinfo=UTC),
    )


@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("instant", INSTANTS)
def test_snapshot_timestamp(zone, instant):
    snapshot = make_snapshot(
        instant.astimezone(zone)
    )

    assert_utc(snapshot.evaluated_at, instant)


@pytest.mark.parametrize("value", INVALID)
def test_invalid_snapshot_timestamp(value):
    with pytest.raises(ValueError, match="evaluated_at"):
        make_snapshot(value)


@pytest.mark.parametrize("zone", ZONES)
def test_historical_alert_timestamp_preserved(zone):
    earlier = T0 - timedelta(days=1)

    alert = make_alert(earlier.astimezone(zone))

    snapshot = make_snapshot(
        T0.astimezone(zone),
        alerts=(alert,),
    )

    assert_utc(snapshot.evaluated_at, T0)
    assert_utc(snapshot.alerts[0].created_at, earlier)
    assert snapshot.alerts[0] is alert


@pytest.mark.parametrize("zone", ZONES)
def test_completeness_equivalent_instant(zone):
    completeness = MonitoringCompleteness(
        evaluated_at=T0,
    )

    snapshot = make_snapshot(
        T0.astimezone(zone),
        completeness=completeness,
    )

    assert_utc(snapshot.evaluated_at, T0)
    assert snapshot.completeness is completeness


@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("offset", (-1, 1))
def test_completeness_timestamp_mismatch(zone, offset):
    completeness = MonitoringCompleteness(
        evaluated_at=T0,
    )

    timestamp = (
        T0 + offset * MICROSECOND
    ).astimezone(zone)

    with pytest.raises(
        ValueError,
        match="Completeness timestamp mismatch",
    ):
        make_snapshot(
            timestamp,
            completeness=completeness,
        )


@pytest.mark.parametrize("previous_zone", ZONES)
@pytest.mark.parametrize("current_zone", ZONES)
def test_change_report_timezone_alignment(
    previous_zone,
    current_zone,
):
    current = T0 + MICROSECOND

    report = make_report(
        T0.astimezone(previous_zone),
        current.astimezone(current_zone),
    )

    assert_utc(report.previous_evaluated_at, T0)
    assert_utc(report.current_evaluated_at, current)


@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("offset", (-1, 0))
def test_change_report_nonincreasing_timestamp(zone, offset):
    current = (
        T0 + offset * MICROSECOND
    ).astimezone(zone)

    with pytest.raises(ValueError, match="later than"):
        make_report(T0, current)


@pytest.mark.parametrize("value", INVALID)
@pytest.mark.parametrize(
    "field",
    ("previous_evaluated_at", "current_evaluated_at"),
)
def test_invalid_change_report_timestamp(field, value):
    report = make_report()

    with pytest.raises(ValueError, match=field):
        replace(report, **{field: value})


@pytest.mark.parametrize("zone", ZONES)
def test_snapshot_comparison_timezone_alignment(zone):
    previous = make_snapshot(
        T0.astimezone(zone)
    )

    current = make_snapshot(T0 + MICROSECOND)

    report = compare_monitoring_snapshots(
        previous,
        current,
    )

    assert_utc(report.previous_evaluated_at, T0)

    assert_utc(
        report.current_evaluated_at,
        T0 + MICROSECOND,
    )

    assert report.change_count == 0


@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("offset", (-1, 0))
def test_snapshot_comparison_nonincreasing_timestamp(
    zone,
    offset,
):
    previous = make_snapshot(T0)

    current = make_snapshot(
        (T0 + offset * MICROSECOND).astimezone(zone)
    )

    with pytest.raises(ValueError):
        compare_monitoring_snapshots(previous, current)


@pytest.mark.parametrize("zone", ZONES)
def test_lifecycle_timestamp_alignment(zone):
    original = make_lifecycle()

    fields = (
        "first_seen_at",
        "last_seen_at",
        "acknowledged_at",
        "resolved_at",
    )

    lifecycle = replace(
        original,
        **{
            field: getattr(
                original, field
            ).astimezone(zone)
            for field in fields
        },
    )

    assert lifecycle == original

    for field in fields:
        assert_utc(
            getattr(lifecycle, field),
            getattr(original, field),
        )


@pytest.mark.parametrize("value", INVALID)
@pytest.mark.parametrize(
    "field",
    (
        "first_seen_at",
        "last_seen_at",
        "acknowledged_at",
        "resolved_at",
    ),
)
def test_invalid_lifecycle_timestamp(field, value):
    if value is None and field in (
        "acknowledged_at",
        "resolved_at",
    ):
        # Optional None is valid at the timestamp layer.
        # Status and pairing rules are tested separately.
        return

    with pytest.raises(ValueError, match=field):
        make_lifecycle(**{field: value})


@pytest.mark.parametrize("zone", ZONES)
def test_active_lifecycle_optional_timestamps(zone):
    lifecycle = make_lifecycle(
        status=AlertLifecycleStatus.ACTIVE,
        first_seen_at=T0.astimezone(zone),
        last_seen_at=T0.astimezone(zone),
        acknowledged_at=None,
        acknowledged_by=None,
        resolved_at=None,
    )

    assert_utc(lifecycle.first_seen_at, T0)
    assert_utc(lifecycle.last_seen_at, T0)

    assert lifecycle.acknowledged_at is None
    assert lifecycle.acknowledged_by is None
    assert lifecycle.resolved_at is None


@pytest.mark.parametrize("zone", ZONES)
def test_acknowledgment_may_follow_last_observation(zone):
    lifecycle = make_lifecycle(
        status=AlertLifecycleStatus.ACKNOWLEDGED,
        first_seen_at=T0.astimezone(zone),
        last_seen_at=T0,
        acknowledged_at=(
            T0 + MICROSECOND
        ).astimezone(zone),
        resolved_at=None,
    )

    assert lifecycle.acknowledged_at > lifecycle.last_seen_at


@pytest.mark.parametrize("zone", ZONES)
def test_acknowledgment_may_precede_later_observation(zone):
    lifecycle = make_lifecycle(
        status=AlertLifecycleStatus.ACKNOWLEDGED,
        first_seen_at=T0,
        last_seen_at=T0 + MICROSECOND,
        acknowledged_at=T0.astimezone(zone),
        resolved_at=None,
    )

    assert lifecycle.acknowledged_at < lifecycle.last_seen_at


def fold_pair():
    eastern = ZoneInfo("America/New_York")

    first = datetime(
        2026, 11, 1, 1, 30,
        tzinfo=eastern,
        fold=0,
    )

    second = first.replace(fold=1)

    return first, second


def test_dst_fold_normalization():
    first, second = fold_pair()

    first_utc = normalize_utc_timestamp(first)
    second_utc = normalize_utc_timestamp(second)

    assert second_utc - first_utc == timedelta(hours=1)

    assert first_utc.hour == 5
    assert second_utc.hour == 6


def test_dst_fold_change_report_forward():
    first, second = fold_pair()

    report = make_report(first, second)

    assert (
        report.current_evaluated_at
        - report.previous_evaluated_at
    ) == timedelta(hours=1)


def test_dst_fold_change_report_reverse():
    first, second = fold_pair()

    with pytest.raises(ValueError, match="later than"):
        make_report(second, first)


def test_dst_fold_snapshot_comparison_forward():
    first, second = fold_pair()

    report = compare_monitoring_snapshots(
        make_snapshot(first),
        make_snapshot(second),
    )

    assert (
        report.current_evaluated_at
        - report.previous_evaluated_at
    ) == timedelta(hours=1)


def test_dst_fold_snapshot_comparison_reverse():
    first, second = fold_pair()

    with pytest.raises(ValueError):
        compare_monitoring_snapshots(
            make_snapshot(second),
            make_snapshot(first),
        )


def test_dst_fold_lifecycle_forward():
    first, second = fold_pair()

    lifecycle = make_lifecycle(
        first_seen_at=first,
        last_seen_at=second,
        acknowledged_at=first,
        resolved_at=second,
    )

    assert (
        lifecycle.last_seen_at
        - lifecycle.first_seen_at
    ) == timedelta(hours=1)


def test_dst_fold_lifecycle_reverse():
    first, second = fold_pair()

    with pytest.raises(ValueError, match="last_seen_at"):
        make_lifecycle(
            first_seen_at=second,
            last_seen_at=first,
            acknowledged_at=second,
            resolved_at=second,
        )


def test_dst_fold_completeness_mismatch():
    first, second = fold_pair()

    completeness = MonitoringCompleteness(
        evaluated_at=first,
    )

    with pytest.raises(
        ValueError,
        match="Completeness timestamp mismatch",
    ):
        make_snapshot(
            second,
            completeness=completeness,
        )
