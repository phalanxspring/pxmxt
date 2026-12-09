"""Regression coverage for accepted historical alert observations."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.database.models import (
    PortfolioAlertLifecycleRecord,
    PortfolioAlertRecord,
)
from app.database.repositories.lifecycle import sync_alert_lifecycle
from app.database.repositories.monitoring import save_monitoring_snapshot
from app.database.repositories.observations import (
    HistoricalObservationError,
    get_open_alert_observations,
)
from app.monitoring.completeness import (
    AlertEvaluationEvidence,
    EvaluationState,
    MonitoringCompleteness,
)
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)


T0 = datetime(2026, 12, 11, 20, 30, tzinfo=timezone.utc)

KEY = ("greek_exposure", "Gross gamma", "SPY", "P001")

SCOPES = (
    (None, None),
    ("SPY", None),
    ("QQQ", None),
    ("SPY", "P001"),
    ("SPY", "P002"),
    ("SPY", "p001"),
    ("SPY", " P001 "),
    ("QQQ", "P001"),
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


def make_alert(
    at=T0,
    *,
    key=KEY,
    severity=AlertSeverity.CRITICAL,
    observed=150.0,
    threshold=100.0,
    alert_id="original",
):
    category, metric, symbol, position = key

    return PortfolioAlert(
        alert_id=alert_id,
        category=AlertCategory(category),
        severity=severity,
        metric=metric,
        message=f"Observation {alert_id}",
        observed_value=observed,
        threshold_value=threshold,
        underlying_symbol=symbol or None,
        position_id=position or None,
        created_at=at,
    )


def identity(alert):
    return (
        alert.category.value,
        alert.metric,
        alert.underlying_symbol or "",
        alert.position_id or "",
    )


def evidence(key=KEY, mode="evaluated"):
    if mode == "evaluated":
        return AlertEvaluationEvidence(
            alert_key=key,
            state=EvaluationState.EVALUATED,
        )

    if mode == "unavailable":
        return AlertEvaluationEvidence(
            alert_key=key,
            state=EvaluationState.UNAVAILABLE,
            diagnostic="Market data unavailable.",
        )

    if mode == "not_evaluated":
        return AlertEvaluationEvidence(
            alert_key=key,
            state=EvaluationState.NOT_EVALUATED,
        )

    if mode == "cleared":
        return AlertEvaluationEvidence(
            alert_key=key,
            state=EvaluationState.EVALUATED,
            diagnostic="Verified condition clearance.",
            condition_cleared=True,
        )

    raise ValueError(mode)


def make_result(at, alerts=(), entries=(), *, legacy=False):
    alerts = tuple(alerts)

    return PortfolioMonitoringResult(
        evaluated_at=at,
        alert_count=len(alerts),
        critical_count=sum(
            a.severity == AlertSeverity.CRITICAL for a in alerts
        ),
        warning_count=sum(
            a.severity == AlertSeverity.WARNING for a in alerts
        ),
        info_count=sum(
            a.severity == AlertSeverity.INFO for a in alerts
        ),
        alerts=alerts,
        completeness=None if legacy else MonitoringCompleteness(
            evaluated_at=at,
            evidence=tuple(entries),
        ),
    )


def persist(session, result):
    snapshot_id = save_monitoring_snapshot(session, result)
    sync_alert_lifecycle(session, result)
    return snapshot_id


def seed(session, alert=None, *, legacy=False):
    alert = make_alert() if alert is None else alert

    snapshot_id = persist(
        session,
        make_result(
            alert.created_at,
            (alert,),
            (evidence(identity(alert)),),
            legacy=legacy,
        ),
    )

    recovered, = get_open_alert_observations(session)

    assert recovered.snapshot_id == snapshot_id
    assert recovered.alert == alert

    return recovered


def test_empty_database(db_session):
    assert get_open_alert_observations(db_session) == ()


@pytest.mark.parametrize("legacy", (False, True))
@pytest.mark.parametrize("severity", tuple(AlertSeverity))
@pytest.mark.parametrize("scope", SCOPES)
def test_exact_provenance(db_session, legacy, severity, scope):
    symbol, position = scope

    alert = make_alert(
        key=("greek_exposure", "Gross gamma",
             symbol or "", position or ""),
        severity=severity,
    )

    recovered = seed(db_session, alert, legacy=legacy)

    assert recovered.alert_key == identity(alert)
    assert recovered.evaluated_at == T0

    lifecycle = db_session.get(
        PortfolioAlertLifecycleRecord,
        recovered.lifecycle_id,
    )

    record = db_session.get(
        PortfolioAlertRecord,
        recovered.alert_record_id,
    )

    assert lifecycle.last_seen_at == T0
    assert record.snapshot_id == recovered.snapshot_id
    assert record.alert_id == alert.alert_id


@pytest.mark.parametrize("observed", (None, 0.0, -1.0, 150.0))
@pytest.mark.parametrize("threshold", (None, 0.0, 100.0))
def test_numeric_provenance(db_session, observed, threshold):
    alert = make_alert(
        observed=observed,
        threshold=threshold,
    )

    recovered = seed(db_session, alert)

    assert recovered.alert.observed_value == observed
    assert recovered.alert.threshold_value == threshold


@pytest.mark.parametrize("mode", (
    "missing",
    "evaluated",
    "unavailable",
    "not_evaluated",
))
@pytest.mark.parametrize("cycles", (1, 3, 10, 30))
def test_incomplete_cycles_preserve_original(
    db_session, mode, cycles,
):
    original = seed(db_session)

    for seconds in range(1, cycles + 1):
        entries = () if mode == "missing" else (evidence(mode=mode),)

        persist(
            db_session,
            make_result(
                T0 + timedelta(seconds=seconds),
                entries=entries,
            ),
        )

        assert get_open_alert_observations(db_session) == (original,)


@pytest.mark.parametrize("mode", (
    "missing",
    "unavailable",
    "not_evaluated",
))
@pytest.mark.parametrize("severity", tuple(AlertSeverity))
@pytest.mark.parametrize("observed", (80.0, 150.0, 200.0))
def test_unverified_observation_preserves_history(
    db_session, mode, severity, observed,
):
    original = seed(db_session)
    at = T0 + timedelta(seconds=1)

    alert = make_alert(
        at,
        severity=severity,
        observed=observed,
        alert_id="unverified",
    )

    entries = () if mode == "missing" else (evidence(mode=mode),)

    persist(
        db_session,
        make_result(at, (alert,), entries),
    )

    assert get_open_alert_observations(db_session) == (original,)


@pytest.mark.parametrize("severity", tuple(AlertSeverity))
@pytest.mark.parametrize("observed", (80.0, 150.0, 200.0))
def test_verified_observation_refresh(
    db_session, severity, observed,
):
    original = seed(db_session)

    at = T0 + timedelta(seconds=1)

    alert = make_alert(
        at,
        severity=severity,
        observed=observed,
        alert_id="verified",
    )

    snapshot_id = persist(
        db_session,
        make_result(at, (alert,), (evidence(),)),
    )

    recovered, = get_open_alert_observations(db_session)

    assert recovered.lifecycle_id == original.lifecycle_id
    assert recovered.snapshot_id == snapshot_id
    assert recovered.snapshot_id != original.snapshot_id
    assert recovered.alert_record_id != original.alert_record_id
    assert recovered.evaluated_at == at
    assert recovered.alert == alert


@pytest.mark.parametrize("mode", (
    "missing",
    "unavailable",
    "not_evaluated",
))
def test_acknowledged_lifecycle_preserves_history(db_session, mode):
    original = seed(db_session)

    lifecycle = db_session.get(
        PortfolioAlertLifecycleRecord,
        original.lifecycle_id,
    )

    lifecycle.status = "acknowledged"
    lifecycle.acknowledged_at = T0
    lifecycle.acknowledged_by = "test-operator"
    db_session.flush()

    for seconds in range(1, 11):
        entries = () if mode == "missing" else (evidence(mode=mode),)

        persist(
            db_session,
            make_result(
                T0 + timedelta(seconds=seconds),
                entries=entries,
            ),
        )

    assert get_open_alert_observations(db_session) == (original,)

    db_session.refresh(lifecycle)

    assert lifecycle.status == "acknowledged"
    assert lifecycle.acknowledged_at == T0
    assert lifecycle.acknowledged_by == "test-operator"
    assert lifecycle.last_seen_at == T0
    assert lifecycle.resolved_at is None


@pytest.mark.parametrize("category", tuple(AlertCategory))
@pytest.mark.parametrize("scope", SCOPES)
def test_exact_category_and_scope(db_session, category, scope):
    symbol, position = scope

    keys = {
        KEY,
        (
            category.value,
            "Gross gamma",
            symbol or "",
            position or "",
        ),
    }

    alerts = tuple(
        make_alert(key=key, alert_id=f"alert-{index}")
        for index, key in enumerate(sorted(keys))
    )

    persist(
        db_session,
        make_result(
            T0,
            alerts,
            tuple(evidence(key) for key in keys),
        ),
    )

    recovered = get_open_alert_observations(db_session)

    assert len(recovered) == len(keys)
    assert {item.alert_key for item in recovered} == keys

    assert {
        item.alert_key: item.alert for item in recovered
    } == {
        identity(alert): alert for alert in alerts
    }


@pytest.mark.parametrize("metric", METRICS)
def test_exact_metric_identity(db_session, metric):
    keys = {
        KEY,
        ("greek_exposure", metric, "SPY", "P001"),
    }

    alerts = tuple(
        make_alert(key=key, alert_id=f"alert-{index}")
        for index, key in enumerate(sorted(keys))
    )

    persist(
        db_session,
        make_result(
            T0,
            alerts,
            tuple(evidence(key) for key in keys),
        ),
    )

    assert {
        item.alert_key
        for item in get_open_alert_observations(db_session)
    } == keys


def test_resolution_and_reopening(db_session):
    original = seed(db_session)

    persist(
        db_session,
        make_result(
            T0 + timedelta(seconds=1),
            entries=(evidence(mode="cleared"),),
        ),
    )

    assert get_open_alert_observations(db_session) == ()

    at = T0 + timedelta(seconds=2)
    reopened = make_alert(at, alert_id="reopened")

    snapshot_id = persist(
        db_session,
        make_result(at, (reopened,), (evidence(),)),
    )

    recovered, = get_open_alert_observations(db_session)

    assert recovered.lifecycle_id != original.lifecycle_id
    assert recovered.snapshot_id == snapshot_id
    assert recovered.alert == reopened

    old_lifecycle = db_session.get(
        PortfolioAlertLifecycleRecord,
        original.lifecycle_id,
    )

    assert old_lifecycle.resolved_at is not None


def test_missing_observation_fails_closed(db_session):
    original = seed(db_session)

    record = db_session.get(
        PortfolioAlertRecord,
        original.alert_record_id,
    )

    db_session.delete(record)
    db_session.flush()

    with pytest.raises(
        HistoricalObservationError,
        match="Missing historical observations",
    ):
        get_open_alert_observations(db_session)


def test_missing_snapshot_timestamp_fails_closed(db_session):
    original = seed(db_session)

    lifecycle = db_session.get(
        PortfolioAlertLifecycleRecord,
        original.lifecycle_id,
    )

    lifecycle.last_seen_at = T0 + timedelta(seconds=1)
    db_session.flush()

    with pytest.raises(
        HistoricalObservationError,
        match="Missing historical observations",
    ):
        get_open_alert_observations(db_session)


def test_ambiguous_observation_fails_closed(db_session):
    original = seed(db_session)
    alert = original.alert

    db_session.add(
        PortfolioAlertRecord(
            snapshot_id=original.snapshot_id,
            alert_id="duplicate",
            category=alert.category.value,
            severity=alert.severity.value,
            metric=alert.metric,
            message="Duplicate historical observation",
            observed_value=alert.observed_value,
            threshold_value=alert.threshold_value,
            underlying_symbol=alert.underlying_symbol,
            position_id=alert.position_id,
            created_at=alert.created_at,
        )
    )

    db_session.flush()

    with pytest.raises(
        HistoricalObservationError,
        match="Ambiguous observation",
    ):
        get_open_alert_observations(db_session)


def test_mixed_historical_timestamps(db_session):
    first = seed(db_session)

    second_key = ("greek_exposure", "Gross gamma", "QQQ", "P002")
    at = T0 + timedelta(seconds=1)

    second = make_alert(
        at,
        key=second_key,
        alert_id="second",
    )

    second_snapshot_id = persist(
        db_session,
        make_result(
            at,
            (second,),
            (
                evidence(KEY, "unavailable"),
                evidence(second_key),
            ),
        ),
    )

    recovered = {
        item.alert_key: item
        for item in get_open_alert_observations(db_session)
    }

    assert recovered[KEY] == first
    assert recovered[second_key].snapshot_id == second_snapshot_id
    assert recovered[second_key].evaluated_at == at
    assert recovered[second_key].alert == second


def test_recovery_from_fresh_session(db_session):
    original = seed(db_session)
    bind = db_session.get_bind()

    db_session.commit()

    with Session(bind) as fresh:
        assert get_open_alert_observations(fresh) == (original,)


@pytest.mark.parametrize("count", (0, 1, 10, 100, 500, 1000, 2000))
def test_constant_query_count(db_session, count):
    alerts = tuple(
        make_alert(
            key=(
                "greek_exposure",
                "Gross gamma",
                "SPY",
                f"P{index:05d}",
            ),
            alert_id=f"alert-{index}",
        )
        for index in range(count)
    )

    persist(
        db_session,
        make_result(
            T0,
            alerts,
            tuple(evidence(identity(alert)) for alert in alerts),
        ),
    )

    db_session.flush()
    db_session.expire_all()

    statements = []
    bind = db_session.get_bind()

    def capture(conn, cursor, statement, parameters, context, many):
        statements.append(statement)

    event.listen(bind, "before_cursor_execute", capture)

    try:
        recovered = get_open_alert_observations(db_session)
    finally:
        event.remove(bind, "before_cursor_execute", capture)

    assert len(recovered) == count
    expected_queries = 1 if count == 0 else 2

    assert len(statements) == expected_queries

    assert all(
        statement.lstrip().upper().startswith("SELECT")
        for statement in statements
    )

    assert [item.lifecycle_id for item in recovered] == sorted(
        item.lifecycle_id for item in recovered
    )

    assert {
        item.alert_key: item.alert for item in recovered
    } == {
        identity(alert): alert for alert in alerts
    }


@pytest.mark.parametrize("snapshot_count", (1, 5, 20))
@pytest.mark.parametrize("alerts_per_snapshot", (1, 10, 50))
def test_bulk_recovery_across_historical_snapshots(
    db_session,
    snapshot_count,
    alerts_per_snapshot,
):
    expected = {}

    for index in range(snapshot_count):
        at = T0 + timedelta(seconds=index)

        alerts = tuple(
            make_alert(
                at,
                key=(
                    "greek_exposure",
                    "Gross gamma",
                    "SPY",
                    f"P{index:04d}-{number:04d}",
                ),
                alert_id=f"historical-{index}-{number}",
            )
            for number in range(alerts_per_snapshot)
        )

        snapshot_id = persist(
            db_session,
            make_result(
                at,
                alerts,
                tuple(
                    evidence(identity(alert))
                    for alert in alerts
                ),
            ),
        )

        for alert in alerts:
            expected[identity(alert)] = (
                snapshot_id,
                at,
                alert,
            )

    db_session.flush()
    db_session.expire_all()

    statements = []
    bind = db_session.get_bind()

    def capture(conn, cursor, statement, parameters, context, many):
        statements.append(statement)

    event.listen(bind, "before_cursor_execute", capture)

    try:
        recovered = get_open_alert_observations(db_session)
    finally:
        event.remove(bind, "before_cursor_execute", capture)

    assert len(statements) == 2

    assert all(
        statement.lstrip().upper().startswith("SELECT")
        for statement in statements
    )

    assert len(recovered) == snapshot_count * alerts_per_snapshot

    assert {
        item.alert_key: (
            item.snapshot_id,
            item.evaluated_at,
            item.alert,
        )
        for item in recovered
    } == expected

    assert [item.lifecycle_id for item in recovered] == sorted(
        item.lifecycle_id for item in recovered
    )


@pytest.mark.parametrize("unrelated_count", (1, 10, 100, 500))
def test_bulk_recovery_ignores_unrelated_historical_alerts(
    db_session,
    unrelated_count,
):
    original = seed(db_session)

    for index in range(unrelated_count):
        db_session.add(
            PortfolioAlertRecord(
                snapshot_id=original.snapshot_id,
                alert_id=f"unrelated-{index}",
                category="greek_exposure",
                severity="warning",
                metric="Gross gamma",
                message="Unrelated historical observation",
                observed_value=50.0,
                threshold_value=100.0,
                underlying_symbol="SPY",
                position_id=f"UNRELATED-{index:05d}",
                created_at=T0,
            )
        )

    db_session.flush()
    db_session.expire_all()

    assert get_open_alert_observations(db_session) == (original,)


@pytest.mark.parametrize("unrelated_count", (1, 10, 100))
def test_bulk_recovery_ignores_resolved_lifecycles(
    db_session,
    unrelated_count,
):
    retained = make_alert(alert_id="retained")

    unrelated = tuple(
        make_alert(
            key=(
                "greek_exposure",
                "Gross gamma",
                "QQQ",
                f"RESOLVED-{index:05d}",
            ),
            alert_id=f"resolved-{index}",
        )
        for index in range(unrelated_count)
    )

    alerts = (retained, *unrelated)

    snapshot_id = persist(
        db_session,
        make_result(
            T0,
            alerts,
            tuple(
                evidence(identity(alert))
                for alert in alerts
            ),
        ),
    )

    at = T0 + timedelta(seconds=1)

    persist(
        db_session,
        make_result(
            at,
            entries=tuple(
                evidence(identity(alert), "cleared")
                for alert in unrelated
            ),
        ),
    )

    db_session.flush()
    db_session.expire_all()

    recovered, = get_open_alert_observations(db_session)

    assert recovered.alert == retained
    assert recovered.snapshot_id == snapshot_id
    assert recovered.evaluated_at == T0
