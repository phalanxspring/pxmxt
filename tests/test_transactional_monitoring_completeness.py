"""End-to-end historical monitoring observation regression."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.database.models import (
    MonitoringSnapshotRecord,
    PortfolioAlertChangeRecord,
    PortfolioAlertLifecycleRecord,
    PortfolioAlertRecord,
)
from app.database.repositories.observations import (
    HistoricalObservationError,
    get_open_alert_observations,
)
from app.database.services import monitoring as service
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


BASE = datetime(
    2026, 12, 11, 20, 0,
    tzinfo=timezone.utc,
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
    ("SPY", "P001"),
    ("QQQ", "P002"),
)


def timestamp(seconds):
    return BASE + timedelta(seconds=seconds)


def identity(alert):
    return (
        alert.category.value,
        alert.metric,
        alert.underlying_symbol or "",
        alert.position_id or "",
    )


def make_alert(
    seconds,
    observed=120.0,
    *,
    metric="Gross gamma",
    category=AlertCategory.GREEK_EXPOSURE,
    severity=AlertSeverity.CRITICAL,
    scope=("SPY", "P001"),
):
    return PortfolioAlert(
        alert_id=str(uuid4()),
        category=category,
        severity=severity,
        metric=metric,
        message=f"{metric}: {observed}",
        observed_value=observed,
        threshold_value=100.0,
        underlying_symbol=scope[0],
        position_id=scope[1],
        created_at=timestamp(seconds),
    )


def evidence(
    alert,
    state=EvaluationState.EVALUATED,
    *,
    cleared=False,
):
    return AlertEvaluationEvidence(
        alert_key=identity(alert),
        state=state,
        diagnostic="Regression evaluation evidence.",
        condition_cleared=cleared,
    )


def snapshot(seconds, alerts=(), *, coverage=()):
    alerts = tuple(alerts)

    completeness = (
        None
        if coverage is None
        else MonitoringCompleteness(
            evaluated_at=timestamp(seconds),
            evidence=tuple(coverage),
        )
    )

    return PortfolioMonitoringResult(
        evaluated_at=timestamp(seconds),
        alert_count=len(alerts),
        critical_count=sum(
            a.severity == AlertSeverity.CRITICAL
            for a in alerts
        ),
        warning_count=sum(
            a.severity == AlertSeverity.WARNING
            for a in alerts
        ),
        info_count=sum(
            a.severity == AlertSeverity.INFO
            for a in alerts
        ),
        alerts=alerts,
        completeness=completeness,
    )


def save(session, seconds, alerts=(), *, coverage=()):
    return service.save_monitoring_cycle(
        session,
        snapshot(
            seconds,
            alerts,
            coverage=coverage,
        ),
    )


def records(session, model):
    result = session.scalars(
        select(model).order_by(model.id)
    ).all()

    return result


def assert_change(
    session,
    cycle,
    *,
    expected,
    previous_cycle,
    source_cycle,
    original_alert,
):
    assert cycle.saved_change_count == 1
    assert cycle.change_report is not None

    change, = cycle.change_report.changes

    assert change.change_type == expected
    assert change.previous_alert == original_alert
    assert change.alert_key == identity(original_alert)

    row, = session.scalars(
        select(PortfolioAlertChangeRecord).where(
            PortfolioAlertChangeRecord.current_snapshot_id
            == cycle.snapshot_id
        )
    ).all()

    assert row.previous_snapshot_id == (
        previous_cycle.snapshot_id
    )

    assert row.previous_observation_snapshot_id == (
        source_cycle.snapshot_id
    )

    assert row.current_snapshot_id == cycle.snapshot_id
    assert tuple(row.alert_key) == identity(original_alert)
    assert row.change_type == expected.value


@pytest.mark.parametrize("metric", METRICS)
@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize(
    ("observed", "expected"),
    (
        (150.0, AlertChangeType.WORSENED),
        (110.0, AlertChangeType.IMPROVED),
    ),
)
def test_recovery_after_multiple_incomplete_cycles(
    db_session,
    metric,
    scope,
    observed,
    expected,
):
    original = make_alert(
        0,
        metric=metric,
        scope=scope,
    )

    first = save(
        db_session,
        0,
        (original,),
        coverage=(evidence(original),),
    )

    for seconds in range(1, 4):
        previous = save(
            db_session,
            seconds,
            coverage=(
                evidence(
                    original,
                    EvaluationState.UNAVAILABLE,
                ),
            ),
        )

        assert previous.saved_change_count == 0

    current = make_alert(
        4,
        observed,
        metric=metric,
        scope=scope,
    )

    recovered = save(
        db_session,
        4,
        (current,),
        coverage=(evidence(current),),
    )

    assert_change(
        db_session,
        recovered,
        expected=expected,
        previous_cycle=previous,
        source_cycle=first,
        original_alert=original,
    )

    lifecycle, = records(
        db_session,
        PortfolioAlertLifecycleRecord,
    )

    assert lifecycle.first_seen_at == timestamp(0)
    assert lifecycle.last_seen_at == timestamp(4)
    assert lifecycle.resolved_at is None

    snapshots = records(
        db_session,
        MonitoringSnapshotRecord,
    )

    assert [row.alert_count for row in snapshots] == [
        1, 0, 0, 0, 1,
    ]

    alerts = records(db_session, PortfolioAlertRecord)

    assert len(alerts) == 2
    assert alerts[0].alert_id == original.alert_id
    assert alerts[1].alert_id == current.alert_id


@pytest.mark.parametrize("gap_count", (1, 3, 10, 30))
@pytest.mark.parametrize(
    "gap_state",
    (
        EvaluationState.UNAVAILABLE,
        EvaluationState.NOT_EVALUATED,
        None,
    ),
)
def test_explicit_clearance_after_incomplete_cycles(
    db_session,
    gap_count,
    gap_state,
):
    original = make_alert(0)

    first = save(
        db_session,
        0,
        (original,),
        coverage=(evidence(original),),
    )

    for seconds in range(1, gap_count + 1):
        coverage = (
            ()
            if gap_state is None
            else (evidence(original, gap_state),)
        )

        previous = save(
            db_session,
            seconds,
            coverage=coverage,
        )

        assert previous.saved_change_count == 0

    cleared = save(
        db_session,
        gap_count + 1,
        coverage=(evidence(original, cleared=True),),
    )

    assert_change(
        db_session,
        cleared,
        expected=AlertChangeType.RESOLVED,
        previous_cycle=previous,
        source_cycle=first,
        original_alert=original,
    )

    lifecycle, = records(
        db_session,
        PortfolioAlertLifecycleRecord,
    )

    assert lifecycle.last_seen_at == timestamp(0)
    assert lifecycle.resolved_at == timestamp(
        gap_count + 1
    )

    assert get_open_alert_observations(db_session) == ()


@pytest.mark.parametrize(
    "state",
    (
        EvaluationState.UNAVAILABLE,
        EvaluationState.NOT_EVALUATED,
        None,
    ),
)
@pytest.mark.parametrize("observed", (110.0, 120.0, 150.0))
def test_unverified_observation_does_not_refresh_baseline(
    db_session,
    state,
    observed,
):
    original = make_alert(0)

    first = save(
        db_session,
        0,
        (original,),
        coverage=(evidence(original),),
    )

    current = make_alert(1, observed)

    coverage = (
        ()
        if state is None
        else (evidence(current, state),)
    )

    cycle = save(
        db_session,
        1,
        (current,),
        coverage=coverage,
    )

    if observed > original.observed_value:
        assert_change(
            db_session,
            cycle,
            expected=AlertChangeType.WORSENED,
            previous_cycle=first,
            source_cycle=first,
            original_alert=original,
        )
    else:
        assert cycle.saved_change_count == 0

    observation, = get_open_alert_observations(
        db_session
    )

    assert observation.snapshot_id == first.snapshot_id
    assert observation.alert == original

    lifecycle, = records(
        db_session,
        PortfolioAlertLifecycleRecord,
    )

    assert lifecycle.last_seen_at == timestamp(0)
    assert lifecycle.resolved_at is None


@pytest.mark.parametrize("gap_count", (1, 3, 10))
def test_legacy_cycles_cannot_restore_implicit_clearance(
    db_session,
    gap_count,
):
    original = make_alert(0)

    first = save(
        db_session,
        0,
        (original,),
        coverage=(evidence(original),),
    )

    for seconds in range(1, gap_count + 1):
        previous = save(
            db_session,
            seconds,
            coverage=None,
        )

        assert previous.saved_change_count == 0

    current = make_alert(gap_count + 1, 150.0)

    recovered = save(
        db_session,
        gap_count + 1,
        (current,),
        coverage=(evidence(current),),
    )

    assert_change(
        db_session,
        recovered,
        expected=AlertChangeType.WORSENED,
        previous_cycle=previous,
        source_cycle=first,
        original_alert=original,
    )


@pytest.mark.parametrize(
    "metric",
    (
        "Expiration proximity",
        "Expiration reconciliation required",
        "Expiration timing unavailable",
    ),
)
def test_legacy_expiration_requires_explicit_clearance(
    db_session,
    metric,
):
    original = make_alert(
        0,
        metric=metric,
        category=AlertCategory.EXPIRATION,
    )

    first = save(
        db_session,
        0,
        (original,),
        coverage=None,
    )

    for seconds in range(1, 4):
        previous = save(
            db_session,
            seconds,
            coverage=None,
        )

        assert previous.saved_change_count == 0

    cleared = save(
        db_session,
        4,
        coverage=(evidence(original, cleared=True),),
    )

    assert_change(
        db_session,
        cleared,
        expected=AlertChangeType.RESOLVED,
        previous_cycle=previous,
        source_cycle=first,
        original_alert=original,
    )


def test_mixed_legacy_expiration_and_financial_alerts(
    db_session,
):
    financial = make_alert(0)

    expiration = make_alert(
        0,
        metric="Expiration reconciliation required",
        category=AlertCategory.EXPIRATION,
    )

    first = save(
        db_session,
        0,
        (financial, expiration),
        coverage=None,
    )

    second = save(
        db_session,
        1,
        coverage=None,
    )

    assert_change(
        db_session,
        second,
        expected=AlertChangeType.RESOLVED,
        previous_cycle=first,
        source_cycle=first,
        original_alert=financial,
    )

    observation, = get_open_alert_observations(
        db_session
    )

    assert observation.alert == expiration

    snapshots = records(
        db_session,
        MonitoringSnapshotRecord,
    )

    assert all(
        not row.has_completeness
        for row in snapshots
    )

    assert all(
        not row.evaluation_evidence
        for row in snapshots
    )


def test_mixed_historical_sources_in_one_cycle(
    db_session,
):
    gamma = make_alert(0, metric="Gross gamma")
    theta = make_alert(0, metric="Gross theta")

    first = save(
        db_session,
        0,
        (gamma, theta),
        coverage=(evidence(gamma), evidence(theta)),
    )

    refreshed_theta = make_alert(
        1,
        130.0,
        metric="Gross theta",
    )

    second = save(
        db_session,
        1,
        (refreshed_theta,),
        coverage=(
            evidence(
                gamma,
                EvaluationState.UNAVAILABLE,
            ),
            evidence(refreshed_theta),
        ),
    )

    third = save(db_session, 2)

    new_gamma = make_alert(
        3,
        150.0,
        metric="Gross gamma",
    )

    new_theta = make_alert(
        3,
        160.0,
        metric="Gross theta",
    )

    fourth = save(
        db_session,
        3,
        (new_gamma, new_theta),
        coverage=(
            evidence(new_gamma),
            evidence(new_theta),
        ),
    )

    assert fourth.saved_change_count == 2

    changes = {
        change.alert_key: change
        for change in fourth.change_report.changes
    }

    assert changes[identity(gamma)].previous_alert == gamma

    assert (
        changes[identity(theta)].previous_alert
        == refreshed_theta
    )

    rows = db_session.scalars(
        select(PortfolioAlertChangeRecord).where(
            PortfolioAlertChangeRecord.current_snapshot_id
            == fourth.snapshot_id
        )
    ).all()

    assert len(rows) == 2

    assert {
        tuple(row.alert_key):
        row.previous_observation_snapshot_id
        for row in rows
    } == {
        identity(gamma): first.snapshot_id,
        identity(theta): second.snapshot_id,
    }

    assert all(
        row.previous_snapshot_id == third.snapshot_id
        for row in rows
    )


@pytest.mark.parametrize(
    "failure_point",
    (
        "save_alert_changes",
        "sync_alert_lifecycle",
    ),
)
def test_transaction_rolls_back_after_partial_write(
    db_session,
    monkeypatch,
    failure_point,
):
    original = make_alert(0)

    first = save(
        db_session,
        0,
        (original,),
        coverage=(evidence(original),),
    )

    save(db_session, 1)

    current = make_alert(2, 150.0)

    original_function = getattr(
        service,
        failure_point,
    )

    def fail_after_write(*args, **kwargs):
        original_function(*args, **kwargs)
        raise RuntimeError("Injected persistence failure")

    with monkeypatch.context() as patch:
        patch.setattr(
            service,
            failure_point,
            fail_after_write,
        )

        with pytest.raises(
            RuntimeError,
            match="Injected persistence failure",
        ):
            save(
                db_session,
                2,
                (current,),
                coverage=(evidence(current),),
            )

    assert not db_session.in_transaction()

    assert len(
        records(db_session, MonitoringSnapshotRecord)
    ) == 2

    assert len(
        records(db_session, PortfolioAlertRecord)
    ) == 1

    assert records(
        db_session,
        PortfolioAlertChangeRecord,
    ) == []

    observation, = get_open_alert_observations(
        db_session
    )

    assert observation.snapshot_id == first.snapshot_id
    assert observation.alert == original

    db_session.rollback()

    retried = save(
        db_session,
        2,
        (current,),
        coverage=(evidence(current),),
    )

    assert retried.saved_change_count == 1


def test_missing_historical_observation_rejects_cycle(
    db_session,
):
    original = make_alert(0)

    save(
        db_session,
        0,
        (original,),
        coverage=(evidence(original),),
    )

    lifecycle, = records(
        db_session,
        PortfolioAlertLifecycleRecord,
    )

    lifecycle.last_seen_at = timestamp(1)
    db_session.commit()

    with pytest.raises(HistoricalObservationError):
        save(db_session, 2)

    assert not db_session.in_transaction()

    assert len(
        records(db_session, MonitoringSnapshotRecord)
    ) == 1

    assert records(
        db_session,
        PortfolioAlertChangeRecord,
    ) == []


@pytest.mark.parametrize("seconds", (-1, 0))
def test_nonincreasing_cycle_rejects_transaction(
    db_session,
    seconds,
):
    original = make_alert(0)

    save(
        db_session,
        0,
        (original,),
        coverage=(evidence(original),),
    )

    with pytest.raises(ValueError):
        save(db_session, seconds)

    assert not db_session.in_transaction()

    assert len(
        records(db_session, MonitoringSnapshotRecord)
    ) == 1
