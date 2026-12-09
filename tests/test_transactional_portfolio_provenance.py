"""Persistent monitoring protection across provenance failures."""

from dataclasses import replace
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.database.models import (
    PortfolioAlertChangeRecord,
)
from app.database.repositories.lifecycle import (
    acknowledge_alert,
    get_alert_lifecycle_history,
)
from app.database.repositories.observations import (
    get_open_alert_observations,
)
from app.database.services.monitoring import (
    save_monitoring_cycle,
)
from app.monitoring.models import (
    AlertChangeType,
    AlertLifecycleStatus,
)

from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
)
from tests.test_unified_monitoring import (
    assessment_for,
    combine,
    identity,
)
from tests.test_financial_evidence_authorization import (
    SCOPES,
    configured_report,
    set_observation,
)
from tests.test_monitoring_availability import (
    KEY as AVAILABILITY_KEY,
    availability_alert,
)
from tests.test_portfolio_provenance import (
    replace_first_leg,
    assert_financial_excluded,
)


FAILURE_MODES = (
    "missing_financial",
    "missing_expiration",
    "missing_both",
    "different_holdings",
)

RECOVERY_OUTCOMES = (
    ("PASS", 0.0, AlertChangeType.RESOLVED),
    ("BREACH", 110.0, AlertChangeType.IMPROVED),
    ("BREACH", 150.0, AlertChangeType.WORSENED),
)


def observation_for(session, key):
    matches = [
        observation
        for observation in get_open_alert_observations(
            session
        )
        if observation.alert_key == key
    ]

    assert len(matches) == 1
    return matches[0]


def lifecycle_for(session, key):
    history = get_alert_lifecycle_history(
        session,
        key,
    )

    assert len(history) == 1
    return history[0]


def changes_for(cycle, key):
    assert cycle.change_report is not None

    return [
        change
        for change in cycle.change_report.changes
        if change.alert_key == key
    ]


def build_result(
    portfolio,
    market_data,
    timestamp,
    scope,
    status,
    observed,
):
    report, check_identity = configured_report(
        portfolio,
        market_data,
        timestamp,
        scope,
    )

    report = set_observation(
        report,
        check_identity,
        status,
        observed,
    )

    assessment = assessment_for(
        portfolio,
        timestamp,
    )

    return assessment, report, (
        "greek_exposure",
        *check_identity,
    )


def apply_provenance_failure(
    portfolio,
    assessment,
    report,
    timestamp,
    mode,
):
    if mode in ("missing_financial", "missing_both"):
        report = replace(
            report,
            portfolio_fingerprint=None,
        )

    if mode in ("missing_expiration", "missing_both"):
        assessment = replace(
            assessment,
            portfolio_fingerprint=None,
        )

    if mode == "different_holdings":
        leg = portfolio.positions[0].legs[0]

        changed = replace_first_leg(
            portfolio,
            quantity=leg.quantity + 1,
        )

        assessment = assessment_for(
            changed,
            timestamp,
        )

        diagnostic = "Portfolio provenance mismatch"

    else:
        diagnostic = "Portfolio provenance unavailable"

    return assert_financial_excluded(
        assessment,
        report,
        diagnostic,
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize("mode", FAILURE_MODES)
@pytest.mark.parametrize(
    ("status", "observed", "expected_change"),
    RECOVERY_OUTCOMES,
)
def test_persistent_provenance_failure_and_recovery(
    db_session,
    strategy,
    scope,
    mode,
    status,
    observed,
    expected_change,
):
    portfolio, market_data = make_portfolio(strategy)

    initial_at = CUTOFF - timedelta(minutes=20)

    assessment, report, key = build_result(
        portfolio,
        market_data,
        initial_at,
        scope,
        "BREACH",
        120.0,
    )

    initial_result = combine(
        assessment,
        report,
    )

    assert availability_alert(initial_result) is None

    original_alert, = [
        alert
        for alert in initial_result.alerts
        if identity(alert) == key
    ]

    initial_cycle = save_monitoring_cycle(
        db_session,
        initial_result,
    )

    initial_lifecycle = lifecycle_for(
        db_session,
        key,
    )

    lifecycle_id = initial_lifecycle.id

    acknowledged_at = initial_at + timedelta(
        seconds=1,
    )

    acknowledged = acknowledge_alert(
        db_session,
        lifecycle_id,
        "provenance-regression",
        acknowledged_at=acknowledged_at,
    )

    assert acknowledged.status == (
        AlertLifecycleStatus.ACKNOWLEDGED
    )

    db_session.commit()

    first_failure_cycle = None

    # Repeated invalid financial PASS observations must
    # never clear or refresh the original critical alert.
    for minute in (1, 2, 3):
        timestamp = initial_at + timedelta(
            minutes=minute,
        )

        assessment, report, current_key = build_result(
            portfolio,
            market_data,
            timestamp,
            scope,
            "PASS",
            0.0,
        )

        assert current_key == key

        failed_result = apply_provenance_failure(
            portfolio,
            assessment,
            report,
            timestamp,
            mode,
        )

        assert not failed_result.completeness.can_resolve(
            key
        )

        failed_cycle = save_monitoring_cycle(
            db_session,
            failed_result,
        )

        if first_failure_cycle is None:
            first_failure_cycle = failed_cycle

        assert changes_for(failed_cycle, key) == []

        lifecycle = lifecycle_for(
            db_session,
            key,
        )

        assert lifecycle.id == lifecycle_id

        assert lifecycle.status == (
            AlertLifecycleStatus.ACKNOWLEDGED
        )

        assert lifecycle.first_seen_at == initial_at
        assert lifecycle.last_seen_at == initial_at
        assert lifecycle.resolved_at is None

        assert lifecycle.acknowledged_at == (
            acknowledged_at
        )

        assert lifecycle.acknowledged_by == (
            "provenance-regression"
        )

        observation = observation_for(
            db_session,
            key,
        )

        assert observation.snapshot_id == (
            initial_cycle.snapshot_id
        )

        assert observation.alert == original_alert

        availability = lifecycle_for(
            db_session,
            AVAILABILITY_KEY,
        )

        assert availability.status == (
            AlertLifecycleStatus.ACTIVE
        )

        assert availability.last_seen_at == timestamp

        availability_observation = observation_for(
            db_session,
            AVAILABILITY_KEY,
        )

        assert availability_observation.snapshot_id == (
            failed_cycle.snapshot_id
        )

        db_session.rollback()

    # Verified matching holdings restore authorization
    # without discarding the original historical baseline.
    recovery_at = initial_at + timedelta(minutes=4)

    assessment, report, recovery_key = build_result(
        portfolio,
        market_data,
        recovery_at,
        scope,
        status,
        observed,
    )

    assert recovery_key == key

    recovered_result = combine(
        assessment,
        report,
    )

    assert availability_alert(recovered_result) is None

    assert recovered_result.completeness.was_evaluated(
        key
    )

    assert recovered_result.completeness.can_resolve(
        key
    ) == (status == "PASS")

    recovered_cycle = save_monitoring_cycle(
        db_session,
        recovered_result,
    )

    change, = changes_for(
        recovered_cycle,
        key,
    )

    assert change.change_type == expected_change
    assert change.previous_alert == original_alert

    rows = db_session.scalars(
        select(PortfolioAlertChangeRecord).where(
            PortfolioAlertChangeRecord.current_snapshot_id
            == recovered_cycle.snapshot_id
        )
    ).all()

    financial_row, = [
        row
        for row in rows
        if tuple(row.alert_key) == key
    ]

    assert financial_row.previous_snapshot_id == (
        failed_cycle.snapshot_id
    )

    assert (
        financial_row.previous_observation_snapshot_id
        == initial_cycle.snapshot_id
    )

    assert financial_row.change_type == (
        expected_change.value
    )

    lifecycle = lifecycle_for(
        db_session,
        key,
    )

    assert lifecycle.id == lifecycle_id
    assert lifecycle.first_seen_at == initial_at

    assert lifecycle.acknowledged_at == (
        acknowledged_at
    )

    assert lifecycle.acknowledged_by == (
        "provenance-regression"
    )

    if status == "PASS":
        assert change.current_alert is None

        assert lifecycle.status == (
            AlertLifecycleStatus.RESOLVED
        )

        assert lifecycle.resolved_at == recovery_at
        assert lifecycle.last_seen_at == initial_at

        assert not any(
            observation.alert_key == key
            for observation in get_open_alert_observations(
                db_session
            )
        )

    else:
        assert change.current_alert is not None

        assert change.current_alert.observed_value == (
            observed
        )

        assert lifecycle.status == (
            AlertLifecycleStatus.ACKNOWLEDGED
        )

        assert lifecycle.resolved_at is None
        assert lifecycle.last_seen_at == recovery_at

        observation = observation_for(
            db_session,
            key,
        )

        assert observation.snapshot_id == (
            recovered_cycle.snapshot_id
        )

        assert observation.alert == change.current_alert

    availability_change, = changes_for(
        recovered_cycle,
        AVAILABILITY_KEY,
    )

    assert availability_change.change_type == (
        AlertChangeType.RESOLVED
    )

    availability = lifecycle_for(
        db_session,
        AVAILABILITY_KEY,
    )

    assert availability.status == (
        AlertLifecycleStatus.RESOLVED
    )

    assert availability.resolved_at == recovery_at

    availability_row, = [
        row
        for row in rows
        if tuple(row.alert_key) == AVAILABILITY_KEY
    ]

    assert (
        availability_row.previous_observation_snapshot_id
        == failed_cycle.snapshot_id
    )

    db_session.rollback()
