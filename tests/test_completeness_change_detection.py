"""Completeness-aware monitoring change detection."""

from datetime import datetime, timedelta, timezone
from itertools import product
from uuid import uuid4

import pytest

from app.monitoring.completeness import (
    AlertEvaluationEvidence,
    EvaluationState,
    MonitoringCompleteness,
)

from app.monitoring.models import (
    AlertCategory,
    AlertChangeType,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)

from app.monitoring.change_detection import (
    compare_monitoring_snapshots,
)


T0 = datetime(
    2026, 12, 11, 20, 30,
    tzinfo=timezone.utc,
)

T1 = T0 + timedelta(seconds=1)

KEY = (
    "greek_exposure",
    "Gross gamma",
    "SPY",
    "P001",
)

OTHER_KEY = (
    "greek_exposure",
    "Gross gamma",
    "SPY",
    "P002",
)

MODES = (
    "legacy",
    "missing",
    "evaluated",
    "unavailable",
    "not_evaluated",
)

CLEARANCE_MODES = MODES + (
    "cleared",
    "other_cleared",
)

SEVERITIES = (
    AlertSeverity.INFO,
    AlertSeverity.WARNING,
    AlertSeverity.CRITICAL,
)

RANK = {
    severity: index
    for index, severity in enumerate(SEVERITIES)
}

METRICS = (
    ("greek_exposure", "Gross gamma", "lower"),
    ("greek_exposure", "Absolute theta", "lower"),
    ("expiration", "Expiration proximity", "higher"),
    (
        "expiration",
        "Expiration reconciliation required",
        "lower",
    ),
    (
        "expiration",
        "Expiration timing unavailable",
        "lower",
    ),
    (
        "greek_exposure",
        "Unconfigured metric",
        "unknown",
    ),
)

VALUES = (
    (100.0, 150.0),
    (150.0, 100.0),
    (100.0, 100.0),
    (100.0, None),
    (None, 100.0),
    (None, None),
)

SCOPES = (
    ("", ""),
    ("SPY", ""),
    ("QQQ", ""),
    ("SPY", "P001"),
    ("SPY", "P002"),
    ("SPY", " P001 "),
    ("SPY", "p001"),
)

DIAGNOSTIC = "Authoritative clearance verified."


def make_completeness(instant, mode, key=KEY):
    if mode == "legacy":
        return None

    if mode == "missing":
        return MonitoringCompleteness(instant)

    if mode in ("cleared", "other_cleared"):
        item = AlertEvaluationEvidence(
            key if mode == "cleared" else OTHER_KEY,
            EvaluationState.EVALUATED,
            DIAGNOSTIC,
            condition_cleared=True,
        )
    else:
        item = AlertEvaluationEvidence(
            key,
            EvaluationState(mode),
            "Regression evaluation diagnostic.",
        )

    return MonitoringCompleteness(
        instant, (item,)
    )


def make_alert(
    instant,
    *,
    severity=AlertSeverity.CRITICAL,
    observed=150.0,
    key=KEY,
):
    return PortfolioAlert(
        alert_id=str(uuid4()),
        category=AlertCategory(key[0]),
        severity=severity,
        metric=key[1],
        message="Regression risk condition.",
        observed_value=observed,
        threshold_value=100.0,
        underlying_symbol=key[2] or None,
        position_id=key[3] or None,
        created_at=instant,
    )


def make_snapshot(
    instant,
    alerts,
    mode,
    key=KEY,
):
    alerts = tuple(alerts)

    return PortfolioMonitoringResult(
        evaluated_at=instant,
        alert_count=len(alerts),
        critical_count=sum(
            item.severity == AlertSeverity.CRITICAL
            for item in alerts
        ),
        warning_count=sum(
            item.severity == AlertSeverity.WARNING
            for item in alerts
        ),
        info_count=sum(
            item.severity == AlertSeverity.INFO
            for item in alerts
        ),
        alerts=alerts,
        completeness=make_completeness(
            instant, mode, key
        ),
    )


def assert_changes(
    previous,
    current,
    expected,
):
    report = compare_monitoring_snapshots(
        previous, current
    )

    actual = tuple(
        change.change_type
        for change in report.changes
    )

    assert actual == expected
    assert report.change_count == len(expected)

    assert report.new_count == expected.count(
        AlertChangeType.NEW
    )

    assert report.worsened_count == expected.count(
        AlertChangeType.WORSENED
    )

    assert report.improved_count == expected.count(
        AlertChangeType.IMPROVED
    )

    assert report.resolved_count == expected.count(
        AlertChangeType.RESOLVED
    )

    assert report.previous_evaluated_at == (
        previous.evaluated_at
    )

    assert report.current_evaluated_at == (
        current.evaluated_at
    )

    return report


@pytest.mark.parametrize("previous_mode", MODES)
@pytest.mark.parametrize(
    "current_mode",
    CLEARANCE_MODES,
)
def test_resolution_authorization(
    previous_mode,
    current_mode,
):
    old = make_alert(T0)

    previous = make_snapshot(
        T0, (old,), previous_mode
    )

    current = make_snapshot(
        T1, (), current_mode
    )

    authorized = (
        current_mode == "cleared"
        or (
            previous_mode == "legacy"
            and current_mode == "legacy"
        )
    )

    expected = (
        (AlertChangeType.RESOLVED,)
        if authorized
        else ()
    )

    report = assert_changes(
        previous, current, expected
    )

    if authorized:
        change = report.changes[0]

        assert change.alert_key == KEY
        assert change.previous_alert == old
        assert change.current_alert is None

        if current_mode == "cleared":
            assert DIAGNOSTIC in change.message


@pytest.mark.parametrize(
    "previous_mode",
    CLEARANCE_MODES,
)
@pytest.mark.parametrize(
    "current_mode",
    MODES + ("other_cleared",),
)
def test_new_alert_preserved(
    previous_mode,
    current_mode,
):
    new = make_alert(T1)

    previous = make_snapshot(
        T0, (), previous_mode
    )

    current = make_snapshot(
        T1, (new,), current_mode
    )

    report = assert_changes(
        previous,
        current,
        (AlertChangeType.NEW,),
    )

    change = report.changes[0]

    assert change.alert_key == KEY
    assert change.previous_alert is None
    assert change.current_alert == new


def expected_transition(
    authorized,
    old_severity,
    new_severity,
    old_value,
    new_value,
    direction,
):
    if RANK[new_severity] > RANK[old_severity]:
        return AlertChangeType.WORSENED

    if (
        RANK[new_severity] < RANK[old_severity]
        and authorized
    ):
        return AlertChangeType.IMPROVED

    if old_value == new_value:
        return None

    if (
        old_value is None
        or new_value is None
        or direction == "unknown"
    ):
        return AlertChangeType.WORSENED

    improved = (
        new_value < old_value
        if direction == "lower"
        else new_value > old_value
    )

    if improved:
        return (
            AlertChangeType.IMPROVED
            if authorized
            else None
        )

    return AlertChangeType.WORSENED


@pytest.mark.parametrize("previous_mode", MODES)
@pytest.mark.parametrize("current_mode", MODES)
@pytest.mark.parametrize(
    "metric_case",
    METRICS,
    ids=[item[1] for item in METRICS],
)
def test_combined_transition_matrix(
    previous_mode,
    current_mode,
    metric_case,
):
    category, metric, direction = metric_case

    key = (
        category, metric, "SPY", "P001"
    )

    authorized = (
        current_mode == "evaluated"
        or (
            previous_mode == "legacy"
            and current_mode == "legacy"
        )
    )

    checked = 0

    for (
        old_severity,
        new_severity,
        value_case,
    ) in product(
        SEVERITIES,
        SEVERITIES,
        VALUES,
    ):
        old_value, new_value = value_case

        old = make_alert(
            T0,
            severity=old_severity,
            observed=old_value,
            key=key,
        )

        new = make_alert(
            T1,
            severity=new_severity,
            observed=new_value,
            key=key,
        )

        previous = make_snapshot(
            T0, (old,), previous_mode, key
        )

        current = make_snapshot(
            T1, (new,), current_mode, key
        )

        movement = expected_transition(
            authorized,
            old_severity,
            new_severity,
            old_value,
            new_value,
            direction,
        )

        expected = (
            ()
            if movement is None
            else (movement,)
        )

        try:
            report = assert_changes(
                previous, current, expected
            )
        except AssertionError as exc:
            raise AssertionError(
                (
                    previous_mode,
                    current_mode,
                    metric,
                    old_severity,
                    new_severity,
                    old_value,
                    new_value,
                    expected,
                )
            ) from exc

        for change in report.changes:
            assert change.alert_key == key
            assert change.previous_alert == old
            assert change.current_alert == new

        checked += 1

    assert checked == 54


@pytest.mark.parametrize(
    "category",
    tuple(AlertCategory),
)
@pytest.mark.parametrize("scope", SCOPES)
def test_exact_clearance_identity(
    category,
    scope,
):
    keys = tuple(
        (
            category.value,
            "Example metric",
            *item,
        )
        for item in SCOPES
    )

    target = (
        category.value,
        "Example metric",
        *scope,
    )

    previous = make_snapshot(
        T0,
        tuple(
            make_alert(T0, key=key)
            for key in keys
        ),
        "missing",
    )

    current = make_snapshot(
        T1, (), "cleared", target
    )

    report = assert_changes(
        previous,
        current,
        (AlertChangeType.RESOLVED,),
    )

    assert report.changes[0].alert_key == target


def test_other_position_clearance_cannot_authorize_improvement():
    old = make_alert(T0, observed=150.0)

    new = make_alert(
        T1,
        severity=AlertSeverity.WARNING,
        observed=120.0,
    )

    previous = make_snapshot(
        T0, (old,), "evaluated"
    )

    current = make_snapshot(
        T1, (new,), "other_cleared"
    )

    assert_changes(previous, current, ())


def test_other_position_clearance_preserves_deterioration():
    old = make_alert(T0, observed=150.0)

    new = make_alert(
        T1,
        severity=AlertSeverity.WARNING,
        observed=180.0,
    )

    previous = make_snapshot(
        T0, (old,), "evaluated"
    )

    current = make_snapshot(
        T1, (new,), "other_cleared"
    )

    assert_changes(
        previous,
        current,
        (AlertChangeType.WORSENED,),
    )


def test_mixed_identity_transitions():
    retained_key = (
        "greek_exposure",
        "Gross gamma",
        "QQQ",
        "P003",
    )

    new_key = (
        "expiration",
        "Expiration reconciliation required",
        "SPY",
        "P001",
    )

    previous = make_snapshot(
        T0,
        (
            make_alert(T0, key=KEY),
            make_alert(T0, key=OTHER_KEY),
            make_alert(T0, key=retained_key),
        ),
        "evaluated",
    )

    current = make_snapshot(
        T1,
        (
            make_alert(
                T1,
                key=OTHER_KEY,
                observed=180.0,
            ),
            make_alert(T1, key=new_key),
        ),
        "cleared",
    )

    report = compare_monitoring_snapshots(
        previous, current
    )

    actual = {
        change.alert_key: change.change_type
        for change in report.changes
    }

    assert actual == {
        KEY: AlertChangeType.RESOLVED,
        OTHER_KEY: AlertChangeType.WORSENED,
        new_key: AlertChangeType.NEW,
    }

    assert retained_key not in actual
    assert report.change_count == 3
    assert report.new_count == 1
    assert report.worsened_count == 1
    assert report.improved_count == 0
    assert report.resolved_count == 1


def test_legacy_resolution_message_preserved():
    previous = make_snapshot(
        T0, (make_alert(T0),), "legacy"
    )

    current = make_snapshot(
        T1, (), "legacy"
    )

    report = assert_changes(
        previous,
        current,
        (AlertChangeType.RESOLVED,),
    )

    assert report.changes[0].message == (
        "Alert resolved: Gross gamma."
    )
