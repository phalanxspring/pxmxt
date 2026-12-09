"""Transactional recovery using actual financial valuations."""

from datetime import timedelta
from functools import lru_cache
from math import isfinite

import pytest
from sqlalchemy import select

from app.analytics.portfolio import (
    calculate_portfolio_greek_breakdown,
)
from app.database.models import (
    MonitoringSnapshotRecord,
    PortfolioAlertChangeRecord,
)
from app.database.repositories.lifecycle import (
    acknowledge_alert,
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
from tests.test_portfolio_monitoring_service import (
    SCOPES,
    gamma_limits,
    run,
    saved_result,
)
from tests.test_transactional_portfolio_provenance import (
    observation_for,
    lifecycle_for,
    changes_for,
)
from tests.test_monitoring_availability import (
    KEY as AVAILABILITY_KEY,
    availability_alert,
)
from tests.test_unified_monitoring import identity


SPOTS = (
    80.0,
    90.0,
    95.0,
    97.5,
    99.0,
    100.0,
    101.0,
    102.5,
    105.0,
    110.0,
    120.0,
)

VOLATILITIES = (
    0.15,
    0.20,
    0.30,
    0.40,
    0.60,
)

OUTCOMES = (
    AlertChangeType.WORSENED,
    AlertChangeType.IMPROVED,
    AlertChangeType.RESOLVED,
)

USERNAME = "market-recovery-regression"


def market_snapshot(data, spot, volatility):
    """Return independent synthetic market observations."""

    return {
        key: {
            **values,
            "spot": spot,
            "volatility": volatility,
        }
        for key, values in data.items()
    }


def gross_gamma(portfolio, data, timestamp):
    breakdown = calculate_portfolio_greek_breakdown(
        portfolio,
        market_data=data,
        evaluated_at=timestamp,
    )

    gamma = breakdown.gross_greeks.gamma

    assert isfinite(gamma)
    assert gamma >= 0

    return gamma


@lru_cache(maxsize=64)
def recovery_candidates(strategy, dte):
    """Select validated inputs without caching mutable holdings."""

    portfolio, market_data = make_portfolio(strategy)

    initial_at = CUTOFF - timedelta(
        days=dte,
        minutes=30,
    )

    recovery_at = initial_at + timedelta(minutes=4)

    candidates = []

    for spot in SPOTS:
        for volatility in VOLATILITIES:
            data = market_snapshot(
                market_data,
                spot,
                volatility,
            )

            gamma = gross_gamma(
                portfolio,
                data,
                recovery_at,
            )

            candidates.append(
                (gamma, spot, volatility)
            )

    candidates.sort()

    low = candidates[0]
    high = candidates[-1]

    assert high[0] > 0

    threshold = high[0] * 0.10

    initial_candidates = []

    for _, spot, volatility in candidates:
        data = market_snapshot(
            market_data,
            spot,
            volatility,
        )

        gamma = gross_gamma(
            portfolio,
            data,
            initial_at,
        )

        if high[0] * 0.40 < gamma < high[0] * 0.75:
            initial_candidates.append(
                (gamma, spot, volatility)
            )

    assert initial_candidates

    initial = min(
        initial_candidates,
        key=lambda item: abs(
            item[0] - high[0] * 0.55
        ),
    )

    improved_candidates = [
        item
        for item in candidates
        if (
            threshold * 1.10
            < item[0]
            < initial[0] * 0.80
        )
    ]

    assert improved_candidates

    improved = min(
        improved_candidates,
        key=lambda item: abs(
            item[0] - initial[0] * 0.50
        ),
    )

    assert low[0] < threshold < improved[0]
    assert improved[0] < initial[0] < high[0]

    return threshold, initial, high, improved, low


def find_alert(result, key):
    matches = [
        alert
        for alert in result.alerts
        if identity(alert) == key
    ]

    assert len(matches) <= 1

    return matches[0] if matches else None


def persisted_change(session, cycle, key):
    rows = session.scalars(
        select(PortfolioAlertChangeRecord).where(
            PortfolioAlertChangeRecord.current_snapshot_id
            == cycle.snapshot_id
        )
    ).all()

    matches = [
        row
        for row in rows
        if tuple(row.alert_key) == key
    ]

    assert len(matches) == 1

    return matches[0]


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize("outcome", OUTCOMES)
def test_market_driven_transactional_recovery(
    db_session,
    strategy,
    dte,
    scope,
    outcome,
):
    portfolio, market_data = make_portfolio(strategy)

    initial_at = CUTOFF - timedelta(
        days=dte,
        minutes=30,
    )

    recovery_at = initial_at + timedelta(minutes=4)

    threshold, initial, high, improved, low = (
        recovery_candidates(strategy, dte)
    )

    limits, key = gamma_limits(
        portfolio,
        scope,
        threshold,
    )

    initial_data = market_snapshot(
        market_data,
        initial[1],
        initial[2],
    )

    # Cycle 1: establish a genuine critical risk breach.
    first = run(
        db_session,
        portfolio,
        initial_data,
        initial_at,
        limits,
    )

    result = saved_result(db_session, first)

    assert availability_alert(result) is None
    assert result.completeness.was_evaluated(key)
    assert not result.completeness.can_resolve(key)

    original = observation_for(db_session, key)

    assert original.snapshot_id == first.snapshot_id
    assert original.evaluated_at == initial_at
    assert original.alert.severity.value == "critical"
    assert original.alert.threshold_value == threshold

    assert original.alert.observed_value == pytest.approx(
        initial[0]
    )

    assert original.alert.observed_value > threshold

    lifecycle = lifecycle_for(db_session, key)
    lifecycle_id = lifecycle.id

    assert lifecycle.status == AlertLifecycleStatus.ACTIVE

    acknowledged_at = initial_at + timedelta(seconds=1)

    acknowledged = acknowledge_alert(
        db_session,
        lifecycle_id,
        USERNAME,
        acknowledged_at=acknowledged_at,
    )

    assert acknowledged.status == (
        AlertLifecycleStatus.ACKNOWLEDGED
    )

    db_session.commit()

    # Cycles 2-4: missing market data cannot clear risk.
    for minute in (1, 2, 3):
        timestamp = initial_at + timedelta(minutes=minute)

        failed = run(
            db_session,
            portfolio,
            {},
            timestamp,
            limits,
        )

        result = saved_result(db_session, failed)

        assert result.evaluated_at == timestamp

        unavailable = availability_alert(result)

        assert unavailable is not None
        assert unavailable.severity.value == "critical"

        assert find_alert(result, key) is None
        assert not result.completeness.was_evaluated(key)
        assert not result.completeness.can_resolve(key)
        assert changes_for(failed, key) == []

        retained = lifecycle_for(db_session, key)

        assert retained.id == lifecycle_id
        assert retained.status == (
            AlertLifecycleStatus.ACKNOWLEDGED
        )

        assert retained.first_seen_at == initial_at
        assert retained.last_seen_at == initial_at
        assert retained.resolved_at is None
        assert retained.acknowledged_at == acknowledged_at
        assert retained.acknowledged_by == USERNAME

        observation = observation_for(db_session, key)

        assert observation.snapshot_id == first.snapshot_id
        assert observation.evaluated_at == initial_at
        assert observation.alert == original.alert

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
            failed.snapshot_id
        )

        db_session.rollback()

    # Cycle 5: restore data with the original risk limits.
    candidate = {
        AlertChangeType.WORSENED: high,
        AlertChangeType.IMPROVED: improved,
        AlertChangeType.RESOLVED: low,
    }[outcome]

    recovery_data = market_snapshot(
        market_data,
        candidate[1],
        candidate[2],
    )

    recovered = run(
        db_session,
        portfolio,
        recovery_data,
        recovery_at,
        limits,
    )

    result = saved_result(db_session, recovered)

    assert result.evaluated_at == recovery_at
    assert availability_alert(result) is None
    assert result.completeness.was_evaluated(key)

    resolved = outcome == AlertChangeType.RESOLVED

    assert result.completeness.can_resolve(key) == resolved

    change, = changes_for(recovered, key)

    assert change.change_type == outcome
    assert change.previous_alert == original.alert

    row = persisted_change(
        db_session,
        recovered,
        key,
    )

    assert row.change_type == outcome.value
    assert row.previous_snapshot_id == failed.snapshot_id

    assert row.previous_observation_snapshot_id == (
        first.snapshot_id
    )

    assert recovered.change_report.previous_evaluated_at == (
        initial_at + timedelta(minutes=3)
    )

    assert recovered.change_report.current_evaluated_at == (
        recovery_at
    )

    lifecycle = lifecycle_for(db_session, key)

    assert lifecycle.id == lifecycle_id
    assert lifecycle.first_seen_at == initial_at
    assert lifecycle.acknowledged_at == acknowledged_at
    assert lifecycle.acknowledged_by == USERNAME

    if resolved:
        assert find_alert(result, key) is None
        assert change.current_alert is None
        assert lifecycle.status == AlertLifecycleStatus.RESOLVED
        assert lifecycle.resolved_at == recovery_at
        assert lifecycle.last_seen_at == initial_at

        assert candidate[0] < threshold

        evidence = result.completeness.evidence_for(key)

        assert evidence.condition_cleared
        assert evidence.diagnostic

    else:
        current = find_alert(result, key)

        assert current is not None
        assert current == change.current_alert
        assert current.severity.value == "critical"
        assert current.threshold_value == threshold

        assert current.observed_value == pytest.approx(
            candidate[0]
        )

        assert current.observed_value > threshold

        if outcome == AlertChangeType.WORSENED:
            assert (
                current.observed_value
                > original.alert.observed_value
            )
        else:
            assert (
                current.observed_value
                < original.alert.observed_value
            )

        assert lifecycle.status == (
            AlertLifecycleStatus.ACKNOWLEDGED
        )

        assert lifecycle.resolved_at is None
        assert lifecycle.last_seen_at == recovery_at

        observation = observation_for(db_session, key)

        assert observation.snapshot_id == (
            recovered.snapshot_id
        )

        assert observation.evaluated_at == recovery_at
        assert observation.alert == current

    availability = lifecycle_for(
        db_session,
        AVAILABILITY_KEY,
    )

    assert availability.status == (
        AlertLifecycleStatus.RESOLVED
    )

    assert availability.resolved_at == recovery_at

    availability_change, = changes_for(
        recovered,
        AVAILABILITY_KEY,
    )

    assert availability_change.change_type == (
        AlertChangeType.RESOLVED
    )

    assert availability_change.current_alert is None

    availability_row = persisted_change(
        db_session,
        recovered,
        AVAILABILITY_KEY,
    )

    assert availability_row.previous_snapshot_id == (
        failed.snapshot_id
    )

    assert availability_row.previous_observation_snapshot_id == (
        failed.snapshot_id
    )

    snapshots = db_session.scalars(
        select(MonitoringSnapshotRecord)
    ).all()

    assert len(snapshots) == 5

    assert all(
        snapshot.has_completeness
        for snapshot in snapshots
    )
