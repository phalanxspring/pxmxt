from dataclasses import replace
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.database.repositories.lifecycle import (
    acknowledge_alert,
    get_alert_lifecycle_history,
    sync_alert_lifecycle,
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
    PortfolioAlertLifecycle,
    PortfolioMonitoringResult,
)


T0 = datetime(2026, 12, 11, 20, 0, tzinfo=timezone.utc)
US = timedelta(microseconds=1)
SECOND = timedelta(seconds=1)

SCOPES = (
    ("", ""),
    ("SPY", ""),
    ("SPY", "P001"),
    ("SPY", " P001 "),
)

CATEGORIES = tuple(AlertCategory)


def key_for(category, scope):
    return (category.value, "Chronology regression", *scope)


def alert_for(key, at):
    return PortfolioAlert(
        alert_id=":".join(key),
        category=AlertCategory(key[0]),
        severity=AlertSeverity.CRITICAL,
        metric=key[1],
        message="Chronology regression alert",
        observed_value=150.0,
        threshold_value=100.0,
        underlying_symbol=key[2] or None,
        position_id=key[3] or None,
        created_at=at,
    )


def snapshot(at, keys=(), cleared=(), unavailable=()):
    alerts = tuple(alert_for(key, at) for key in keys)

    evidence = tuple(
        AlertEvaluationEvidence(
            key,
            EvaluationState.EVALUATED,
            "Observation evaluated.",
        )
        for key in keys
        if key not in unavailable
    ) + tuple(
        AlertEvaluationEvidence(
            key,
            EvaluationState.EVALUATED,
            "Condition explicitly cleared.",
            True,
        )
        for key in cleared
    ) + tuple(
        AlertEvaluationEvidence(
            key,
            EvaluationState.UNAVAILABLE,
            "Observation unavailable.",
        )
        for key in unavailable
    )

    return PortfolioMonitoringResult(
        evaluated_at=at,
        alert_count=len(alerts),
        critical_count=len(alerts),
        warning_count=0,
        info_count=0,
        alerts=alerts,
        completeness=MonitoringCompleteness(at, evidence),
    )


def history(session, key):
    return get_alert_lifecycle_history(session, key)


def seed(session, key, at=T0):
    assert sync_alert_lifecycle(
        session, snapshot(at, (key,))
    ) == 1

    session.commit()
    return history(session, key)[0]


@pytest.mark.parametrize("category", CATEGORIES)
@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize("offset", (-US, timedelta(0), US))
def test_observation_chronology(
    db_session, category, scope, offset
):
    key = key_for(category, scope)
    original = seed(db_session, key)

    at = T0 + offset

    if offset < timedelta(0):
        with pytest.raises(ValueError, match="last_seen_at"):
            sync_alert_lifecycle(
                db_session, snapshot(at, (key,))
            )

        assert history(db_session, key)[0] == original

    else:
        changed = sync_alert_lifecycle(
            db_session, snapshot(at, (key,))
        )

        assert changed == int(offset > timedelta(0))

        updated = history(db_session, key)[0]
        assert updated.id == original.id
        assert updated.first_seen_at == T0
        assert updated.last_seen_at == at


@pytest.mark.parametrize("category", CATEGORIES)
@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize("offset", (-US, timedelta(0), US))
@pytest.mark.parametrize("acknowledged", (False, True))
def test_resolution_chronology(
    db_session, category, scope, offset, acknowledged
):
    key = key_for(category, scope)
    original = seed(db_session, key)

    boundary = T0 + SECOND

    sync_alert_lifecycle(
        db_session, snapshot(boundary, (key,))
    )

    if acknowledged:
        boundary += SECOND

        acknowledge_alert(
            db_session,
            original.id,
            "chronology-regression",
            boundary,
        )

    db_session.commit()
    before = history(db_session, key)[0]

    at = boundary + offset
    result = snapshot(at, cleared=(key,))

    if offset < timedelta(0):
        with pytest.raises(
            ValueError,
            match="acknowledged_at|last_seen_at",
        ):
            sync_alert_lifecycle(db_session, result)

        assert history(db_session, key)[0] == before

    else:
        assert sync_alert_lifecycle(
            db_session, result
        ) == 1

        resolved = history(db_session, key)[0]

        assert resolved.status == AlertLifecycleStatus.RESOLVED
        assert resolved.resolved_at == at
        assert resolved.last_seen_at == before.last_seen_at
        assert resolved.acknowledged_at == before.acknowledged_at


@pytest.mark.parametrize("category", CATEGORIES)
@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize("offset", (-US, timedelta(0), US))
def test_reappearance_chronology(
    db_session, category, scope, offset
):
    key = key_for(category, scope)
    original = seed(db_session, key)

    resolved_at = T0 + SECOND

    assert sync_alert_lifecycle(
        db_session,
        snapshot(resolved_at, cleared=(key,)),
    ) == 1

    db_session.commit()

    at = resolved_at + offset
    result = snapshot(at, (key,))

    if offset <= timedelta(0):
        with pytest.raises(
            ValueError, match="previous resolution"
        ):
            sync_alert_lifecycle(db_session, result)

        assert len(history(db_session, key)) == 1

    else:
        assert sync_alert_lifecycle(
            db_session, result
        ) == 1

        old, new = history(db_session, key)

        assert old.id == original.id
        assert old.resolved_at == resolved_at
        assert new.id != old.id
        assert new.first_seen_at == at
        assert new.status == AlertLifecycleStatus.ACTIVE


@pytest.mark.parametrize("category", CATEGORIES)
@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize("present", (False, True))
def test_incomplete_backward_observation(
    db_session, category, scope, present
):
    key = key_for(category, scope)
    original = seed(db_session, key)

    result = snapshot(
        T0 - US,
        (key,) if present else (),
        unavailable=(key,),
    )

    assert sync_alert_lifecycle(
        db_session, result
    ) == 0

    assert history(db_session, key)[0] == original


@pytest.mark.parametrize("category", CATEGORIES)
def test_invalid_batch_does_not_mutate_other_episodes(
    db_session, category
):
    older = key_for(category, ("SPY", "older"))
    newer = key_for(category, ("SPY", "newer"))
    new = key_for(category, ("SPY", "new"))

    seed(db_session, older)
    seed(db_session, newer, T0 + 2 * SECOND)

    before_older = history(db_session, older)[0]
    before_newer = history(db_session, newer)[0]

    result = snapshot(
        T0 + SECOND,
        (older, newer, new),
    )

    with pytest.raises(ValueError, match="last_seen_at"):
        sync_alert_lifecycle(db_session, result)

    # Deliberately inspect without rolling back first.
    assert history(db_session, older)[0] == before_older
    assert history(db_session, newer)[0] == before_newer
    assert history(db_session, new) == []
    assert not db_session.new
    assert not db_session.dirty


def test_domain_chronology():
    key = key_for(AlertCategory.RISK_LIMIT, ("", ""))

    original = PortfolioAlertLifecycle(
        id=1,
        alert_key=key,
        status=AlertLifecycleStatus.ACTIVE,
        first_seen_at=T0,
        last_seen_at=T0 + SECOND,
    )

    with pytest.raises(ValueError, match="last_seen_at"):
        replace(original, last_seen_at=T0 - US)

    with pytest.raises(ValueError, match="acknowledged_at"):
        replace(
            original,
            status=AlertLifecycleStatus.ACKNOWLEDGED,
            acknowledged_at=T0 - US,
            acknowledged_by="test",
        )

    with pytest.raises(ValueError, match="resolved_at"):
        replace(
            original,
            status=AlertLifecycleStatus.RESOLVED,
            resolved_at=T0,
        )

    with pytest.raises(ValueError, match="acknowledged_at"):
        replace(
            original,
            status=AlertLifecycleStatus.RESOLVED,
            acknowledged_at=T0 + 2 * SECOND,
            acknowledged_by="test",
            resolved_at=T0 + SECOND,
        )


@pytest.mark.parametrize("category", CATEGORIES)
def test_dst_fold_chronology(db_session, category):
    eastern = ZoneInfo("America/New_York")

    first = datetime(
        2026, 11, 1, 1, 30,
        tzinfo=eastern,
        fold=0,
    )

    second = first.replace(fold=1)

    key = key_for(category, ("SPY", "DST"))
    original = seed(db_session, key, first)

    assert sync_alert_lifecycle(
        db_session, snapshot(second, (key,))
    ) == 1

    updated = history(db_session, key)[0]

    assert updated.id == original.id
    assert updated.last_seen_at - updated.first_seen_at == (
        timedelta(hours=1)
    )

    with pytest.raises(ValueError, match="last_seen_at"):
        sync_alert_lifecycle(
            db_session, snapshot(first, (key,))
        )


@pytest.mark.parametrize("category", CATEGORIES)
def test_acknowledgement_timezone_alignment(
    db_session, category
):
    key = key_for(category, ("SPY", "ACK"))
    original = seed(db_session, key)

    eastern = ZoneInfo("America/New_York")

    with pytest.raises(ValueError, match="first_seen_at"):
        acknowledge_alert(
            db_session,
            original.id,
            "test",
            (T0 - US).astimezone(eastern),
        )

    acknowledged = acknowledge_alert(
        db_session,
        original.id,
        "first-user",
        T0.astimezone(eastern),
    )

    assert acknowledged.acknowledged_at == T0
    assert acknowledged.acknowledged_at.tzinfo is timezone.utc

    repeated = acknowledge_alert(
        db_session,
        original.id,
        "second-user",
        T0 + SECOND,
    )

    assert repeated == acknowledged
