from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from app.database.repositories.lifecycle import (
    acknowledge_alert,
    get_alert_lifecycle_history,
    sync_alert_lifecycle,
)
from app.database.repositories.monitoring import (
    save_monitoring_snapshot,
)
from app.monitoring.completeness import (
    AlertEvaluationEvidence,
    EvaluationState,
    MonitoringCompleteness,
)
from app.monitoring.models import (
    AlertCategory,
    AlertLifecycleStatus,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)


T0 = datetime(2026, 12, 11, 20, 30, tzinfo=timezone.utc)

KEY = ("greek_exposure", "Gross gamma", "SPY", "P001")
OTHER_KEY = ("greek_exposure", "Gross gamma", "SPY", "P002")

EXPIRATION_KEY = (
    "expiration",
    "Expiration reconciliation required",
    "SPY",
    "P001",
)

MODES = (
    "legacy",
    "missing",
    "evaluated",
    "unavailable",
    "not_evaluated",
    "cleared",
    "other_cleared",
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

CATEGORIES = tuple(category.value for category in AlertCategory)


def instant(seconds):
    return T0 + timedelta(seconds=seconds)


def make_alert(at, key=KEY, severity=AlertSeverity.CRITICAL):
    category, metric, symbol, position = key

    return PortfolioAlert(
        alert_id=f"{category}:{metric}:{symbol}:{position}",
        category=AlertCategory(category),
        severity=severity,
        metric=metric,
        message="Lifecycle regression alert",
        observed_value=150.0,
        threshold_value=100.0,
        underlying_symbol=symbol or None,
        position_id=position or None,
        created_at=at,
    )


def make_completeness(at, mode, key=KEY):
    if mode == "legacy":
        return None

    if mode == "missing":
        return MonitoringCompleteness(at)

    if mode == "other_cleared":
        other = (
            key[0],
            key[1] + " unrelated",
            key[2],
            key[3],
        )

        return MonitoringCompleteness(
            at,
            (
                AlertEvaluationEvidence(
                    other,
                    EvaluationState.EVALUATED,
                    "Unrelated condition cleared.",
                    True,
                ),
            ),
        )

    states = {
        "evaluated": EvaluationState.EVALUATED,
        "unavailable": EvaluationState.UNAVAILABLE,
        "not_evaluated": EvaluationState.NOT_EVALUATED,
        "cleared": EvaluationState.EVALUATED,
    }

    return MonitoringCompleteness(
        at,
        (
            AlertEvaluationEvidence(
                key,
                states[mode],
                f"Regression evidence: {mode}",
                mode == "cleared",
            ),
        ),
    )


def make_result(at, alerts=(), mode="legacy", key=KEY):
    return PortfolioMonitoringResult(
        evaluated_at=at,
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
        alerts=tuple(alerts),
        completeness=make_completeness(at, mode, key),
    )


def persist(session, result):
    save_monitoring_snapshot(session, result)
    changed = sync_alert_lifecycle(session, result)
    session.commit()
    return changed


def history(session, key=KEY):
    return get_alert_lifecycle_history(session, key)


def seed(session, key=KEY, *, aware=True, acknowledged=False):
    mode = "evaluated" if aware else "legacy"

    assert persist(
        session,
        make_result(
            T0,
            (make_alert(T0, key),),
            mode,
            key,
        ),
    ) == 1

    record = history(session, key)[0]

    if acknowledged:
        acknowledge_alert(
            session,
            record.id,
            "nodeadmin",
            instant(1),
        )

    session.commit()
    return record.id


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("aware", (False, True))
@pytest.mark.parametrize("acknowledged", (False, True))
@pytest.mark.parametrize("key", (KEY, EXPIRATION_KEY))
def test_resolution_authorization(
    db_session, mode, aware, acknowledged, key
):
    lifecycle_id = seed(
        db_session,
        key,
        aware=aware,
        acknowledged=acknowledged,
    )

    changed = persist(
        db_session,
        make_result(instant(10), mode=mode, key=key),
    )

    record = history(db_session, key)[0]

    should_resolve = (
        mode == "cleared"
        or (
            mode == "legacy"
            and not aware
            and key[0] != "expiration"
        )
    )

    assert changed == int(should_resolve)
    assert record.id == lifecycle_id
    assert record.first_seen_at == T0
    assert record.last_seen_at == T0

    if should_resolve:
        assert record.status == AlertLifecycleStatus.RESOLVED
        assert record.resolved_at == instant(10)
    else:
        expected = (
            AlertLifecycleStatus.ACKNOWLEDGED
            if acknowledged
            else AlertLifecycleStatus.ACTIVE
        )
        assert record.status == expected
        assert record.resolved_at is None

    assert record.acknowledged_by == (
        "nodeadmin" if acknowledged else None
    )
    assert record.acknowledged_at == (
        instant(1) if acknowledged else None
    )


@pytest.mark.parametrize(
    "mode",
    tuple(mode for mode in MODES if mode != "cleared"),
)
@pytest.mark.parametrize("aware", (False, True))
@pytest.mark.parametrize("acknowledged", (False, True))
@pytest.mark.parametrize("key", (KEY, EXPIRATION_KEY))
def test_observation_refresh_authorization(
    db_session, mode, aware, acknowledged, key
):
    lifecycle_id = seed(
        db_session,
        key,
        aware=aware,
        acknowledged=acknowledged,
    )

    at = instant(10)

    changed = persist(
        db_session,
        make_result(
            at,
            (make_alert(at, key, AlertSeverity.WARNING),),
            mode,
            key,
        ),
    )

    should_refresh = (
        mode == "evaluated"
        or (
            mode == "legacy"
            and not aware
            and key[0] != "expiration"
        )
    )

    record = history(db_session, key)[0]

    assert changed == int(should_refresh)
    assert record.id == lifecycle_id
    assert record.first_seen_at == T0
    assert record.last_seen_at == (
        at if should_refresh else T0
    )
    assert record.resolved_at is None
    assert record.status == (
        AlertLifecycleStatus.ACKNOWLEDGED
        if acknowledged
        else AlertLifecycleStatus.ACTIVE
    )
    assert record.acknowledged_by == (
        "nodeadmin" if acknowledged else None
    )
    assert record.acknowledged_at == (
        instant(1) if acknowledged else None
    )


@pytest.mark.parametrize("category", CATEGORIES)
@pytest.mark.parametrize("scope", SCOPES)
def test_exact_identity_clearance(
    db_session, category, scope
):
    symbol, position = scope
    key = (category, "Gross gamma", symbol, position)

    other = (
        category,
        "Gross gamma unrelated",
        symbol,
        position,
    )

    persist(
        db_session,
        make_result(
            T0,
            (make_alert(T0, key), make_alert(T0, other)),
            "evaluated",
            key,
        ),
    )

    assert persist(
        db_session,
        make_result(
            instant(10),
            mode="cleared",
            key=key,
        ),
    ) == 1

    assert history(db_session, key)[0].status == (
        AlertLifecycleStatus.RESOLVED
    )

    assert history(db_session, other)[0].status == (
        AlertLifecycleStatus.ACTIVE
    )


@pytest.mark.parametrize("target_scope", SCOPES)
@pytest.mark.parametrize("other_scope", SCOPES)
def test_scope_isolation(
    db_session, target_scope, other_scope
):
    target = ("greek_exposure", "Gross gamma", *target_scope)
    other = ("greek_exposure", "Gross gamma", *other_scope)

    seed(db_session, target)

    changed = persist(
        db_session,
        make_result(
            instant(10),
            mode="cleared",
            key=other,
        ),
    )

    same_identity = target == other

    assert changed == int(same_identity)
    assert history(db_session, target)[0].status == (
        AlertLifecycleStatus.RESOLVED
        if same_identity
        else AlertLifecycleStatus.ACTIVE
    )


@pytest.mark.parametrize("acknowledged", (False, True))
@pytest.mark.parametrize("key", (KEY, EXPIRATION_KEY))
@pytest.mark.parametrize("cycle_count", (2, 5, 20))
def test_repeated_incomplete_cycles(
    db_session, acknowledged, key, cycle_count
):
    lifecycle_id = seed(
        db_session,
        key,
        acknowledged=acknowledged,
    )

    modes = (
        "missing",
        "unavailable",
        "not_evaluated",
        "legacy",
        "evaluated",
        "other_cleared",
    )

    for index in range(cycle_count):
        at = instant(10 + index)

        assert persist(
            db_session,
            make_result(
                at,
                mode=modes[index % len(modes)],
                key=key,
            ),
        ) == 0

        records = history(db_session, key)

        assert len(records) == 1
        assert records[0].id == lifecycle_id
        assert records[0].last_seen_at == T0
        assert records[0].resolved_at is None

    assert persist(
        db_session,
        make_result(
            instant(100),
            mode="cleared",
            key=key,
        ),
    ) == 1

    record = history(db_session, key)[0]

    assert record.status == AlertLifecycleStatus.RESOLVED
    assert record.resolved_at == instant(100)
    assert record.last_seen_at == T0
    assert record.acknowledged_by == (
        "nodeadmin" if acknowledged else None
    )


@pytest.mark.parametrize("key", (KEY, EXPIRATION_KEY))
@pytest.mark.parametrize("mode", ("missing", "legacy", "unavailable"))
def test_completeness_awareness_across_sessions(
    test_engine, key, mode
):
    with Session(test_engine) as first:
        lifecycle_id = seed(first, key, acknowledged=True)

    with Session(test_engine) as second:
        assert persist(
            second,
            make_result(
                instant(10),
                mode=mode,
                key=key,
            ),
        ) == 0

    with Session(test_engine) as third:
        assert persist(
            third,
            make_result(
                instant(20),
                mode="legacy",
                key=key,
            ),
        ) == 0

        record = history(third, key)[0]

        assert record.id == lifecycle_id
        assert record.status == AlertLifecycleStatus.ACKNOWLEDGED
        assert record.last_seen_at == T0
        assert record.acknowledged_by == "nodeadmin"
        assert record.resolved_at is None


def test_explicit_empty_snapshot_activates_protection(db_session):
    seed(db_session, aware=False)

    assert persist(
        db_session,
        make_result(instant(10), mode="missing"),
    ) == 0

    assert persist(
        db_session,
        make_result(instant(20), mode="legacy"),
    ) == 0

    record = history(db_session)[0]

    assert record.status == AlertLifecycleStatus.ACTIVE
    assert record.last_seen_at == T0
    assert record.resolved_at is None


@pytest.mark.parametrize("key", (KEY, EXPIRATION_KEY))
@pytest.mark.parametrize(
    "mode",
    tuple(mode for mode in MODES if mode != "cleared"),
)
def test_new_alert_creation_remains_conservative(
    db_session, key, mode
):
    assert persist(
        db_session,
        make_result(
            T0,
            (make_alert(T0, key),),
            mode,
            key,
        ),
    ) == 1

    record = history(db_session, key)[0]

    assert record.status == AlertLifecycleStatus.ACTIVE
    assert record.first_seen_at == T0
    assert record.last_seen_at == T0
    assert record.resolved_at is None


@pytest.mark.parametrize("key", (KEY, EXPIRATION_KEY))
def test_reappearance_after_verified_resolution(db_session, key):
    original_id = seed(
        db_session,
        key,
        acknowledged=True,
    )

    persist(
        db_session,
        make_result(
            instant(10),
            mode="cleared",
            key=key,
        ),
    )

    at = instant(20)

    assert persist(
        db_session,
        make_result(
            at,
            (make_alert(at, key),),
            "evaluated",
            key,
        ),
    ) == 1

    old, new = history(db_session, key)

    assert old.id == original_id
    assert old.status == AlertLifecycleStatus.RESOLVED
    assert old.acknowledged_by == "nodeadmin"
    assert old.resolved_at == instant(10)

    assert new.id != original_id
    assert new.status == AlertLifecycleStatus.ACTIVE
    assert new.first_seen_at == at
    assert new.last_seen_at == at
    assert new.acknowledged_by is None


@pytest.mark.parametrize("key", (KEY, EXPIRATION_KEY))
@pytest.mark.parametrize("operation", ("resolve", "refresh"))
def test_lifecycle_rollback(db_session, key, operation):
    lifecycle_id = seed(
        db_session,
        key,
        acknowledged=True,
    )

    at = instant(10)

    if operation == "resolve":
        result = make_result(at, mode="cleared", key=key)
    else:
        result = make_result(
            at,
            (make_alert(at, key),),
            "evaluated",
            key,
        )

    save_monitoring_snapshot(db_session, result)

    assert sync_alert_lifecycle(db_session, result) == 1

    db_session.rollback()

    record = history(db_session, key)[0]

    assert record.id == lifecycle_id
    assert record.status == AlertLifecycleStatus.ACKNOWLEDGED
    assert record.last_seen_at == T0
    assert record.resolved_at is None
    assert record.acknowledged_by == "nodeadmin"


def test_mixed_financial_and_expiration_lifecycles(db_session):
    original_id = seed(db_session, acknowledged=True)

    at = instant(10)

    assert persist(
        db_session,
        make_result(
            at,
            (make_alert(at, EXPIRATION_KEY),),
            "evaluated",
            EXPIRATION_KEY,
        ),
    ) == 1

    financial = history(db_session, KEY)[0]
    expiration = history(db_session, EXPIRATION_KEY)[0]

    assert financial.id == original_id
    assert financial.status == AlertLifecycleStatus.ACKNOWLEDGED
    assert financial.last_seen_at == T0
    assert financial.resolved_at is None

    assert expiration.status == AlertLifecycleStatus.ACTIVE
    assert expiration.first_seen_at == at

    assert persist(
        db_session,
        make_result(
            instant(20),
            mode="cleared",
            key=KEY,
        ),
    ) == 1

    assert history(db_session, KEY)[0].status == (
        AlertLifecycleStatus.RESOLVED
    )

    assert history(db_session, EXPIRATION_KEY)[0].status == (
        AlertLifecycleStatus.ACTIVE
    )
