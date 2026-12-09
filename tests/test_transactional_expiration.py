"""Transactional expiration monitoring and recovery regression."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from app.analytics.portfolio import Portfolio
from app.database.repositories.lifecycle import acknowledge_alert
from app.market_calendar import MarketCalendarError
from app.monitoring.completeness import EvaluationState
from app.monitoring.models import (
    AlertChangeType,
    AlertLifecycleStatus,
    AlertSeverity,
)

from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
)
from tests.test_portfolio_monitoring_service import (
    run,
    saved_result,
)
from tests.test_monitoring_availability import availability_alert
from tests.test_unified_monitoring import identity
from tests.test_transactional_portfolio_provenance import (
    observation_for,
    lifecycle_for,
    changes_for,
)


VERTICALS = (
    "bull_put",
    "bear_call",
    "bull_call",
    "bear_put",
)

PROXIMITY = "Expiration proximity"
RECONCILIATION = "Expiration reconciliation required"
UNAVAILABLE = "Expiration timing unavailable"


def expiration_key(position, metric):
    return (
        "expiration",
        metric,
        position.underlying_symbol,
        position.position_id,
    )


def alert_for(result, key):
    matches = [
        alert for alert in result.alerts
        if identity(alert) == key
    ]
    assert len(matches) <= 1
    return matches[0] if matches else None


def cycle(session, portfolio, market_data, timestamp):
    assert not session.in_transaction()

    result = run(
        session,
        portfolio,
        market_data,
        timestamp,
        permissive_limits(),
    )

    assert not session.in_transaction()
    return result


def remove_leg_metadata(portfolio, index):
    position = portfolio.positions[0]

    legs = tuple(
        replace(leg, contract=None) if i == index else leg
        for i, leg in enumerate(position.legs)
    )

    return replace(
        portfolio,
        positions=(replace(position, legs=legs),),
    )


def acknowledge(session, key, timestamp):
    lifecycle = lifecycle_for(session, key)

    acknowledge_alert(
        session,
        lifecycle.id,
        "expiration-regression",
        acknowledged_at=timestamp,
    )

    session.commit()
    return lifecycle.id


def assert_retained(session, key, original, lifecycle_id):
    lifecycle = lifecycle_for(session, key)
    observation = observation_for(session, key)

    assert lifecycle.id == lifecycle_id
    assert lifecycle.status == AlertLifecycleStatus.ACKNOWLEDGED
    assert lifecycle.acknowledged_by == "expiration-regression"
    assert lifecycle.resolved_at is None
    assert observation.snapshot_id == original.snapshot_id
    assert lifecycle.last_seen_at == observation.evaluated_at


@pytest.mark.parametrize("strategy", VERTICALS)
@pytest.mark.parametrize("leg_index", (0, 1))
def test_partial_metadata_loss_and_recovery(
    db_session, strategy, leg_index
):
    portfolio, data = make_portfolio(strategy)
    position = portfolio.positions[0]

    proximity = expiration_key(position, PROXIMITY)
    unavailable = expiration_key(position, UNAVAILABLE)

    start = CUTOFF - timedelta(minutes=30)

    original = cycle(db_session, portfolio, data, start)

    lifecycle_id = acknowledge(
        db_session, proximity, start
    )

    incomplete = remove_leg_metadata(portfolio, leg_index)

    for seconds in (1, 2, 3):
        failed = cycle(
            db_session,
            incomplete,
            data,
            start + timedelta(seconds=seconds),
        )

        result = saved_result(db_session, failed)

        assert availability_alert(result) is not None
        assert alert_for(result, unavailable).observed_value == 1
        assert result.completeness.state_for(proximity) == (
            EvaluationState.UNAVAILABLE
        )
        assert not result.completeness.can_resolve(proximity)

        assert_retained(
            db_session, proximity, original, lifecycle_id
        )

        assert all(
            change.change_type not in (
                AlertChangeType.IMPROVED,
                AlertChangeType.RESOLVED,
            )
            for change in changes_for(failed, proximity)
        )

        db_session.rollback()

    recovered = cycle(
        db_session,
        portfolio,
        data,
        start + timedelta(seconds=4),
    )

    result = saved_result(db_session, recovered)

    assert availability_alert(result) is None
    assert alert_for(result, unavailable) is None
    assert result.completeness.can_resolve(unavailable)
    assert result.completeness.was_evaluated(proximity)

    observation = observation_for(db_session, proximity)
    assert observation.snapshot_id == recovered.snapshot_id

    lifecycle = lifecycle_for(db_session, proximity)
    assert lifecycle.id == lifecycle_id
    assert lifecycle.status == AlertLifecycleStatus.ACKNOWLEDGED

    changes = changes_for(recovered, unavailable)
    assert len(changes) == 1
    assert changes[0].change_type == AlertChangeType.RESOLVED


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_calendar_outage_and_recovery(
    db_session, monkeypatch, strategy
):
    from app import expiration_time

    portfolio, data = make_portfolio(strategy)
    position = portfolio.positions[0]

    proximity = expiration_key(position, PROXIMITY)
    unavailable = expiration_key(position, UNAVAILABLE)

    start = CUTOFF - timedelta(minutes=30)

    original = cycle(db_session, portfolio, data, start)

    lifecycle_id = acknowledge(
        db_session, proximity, start
    )

    def unavailable_calendar(*args, **kwargs):
        raise MarketCalendarError("Synthetic calendar outage")

    with monkeypatch.context() as patch:
        patch.setattr(
            expiration_time,
            "get_market_session",
            unavailable_calendar,
        )

        for seconds in (1, 2, 3):
            failed = cycle(
                db_session,
                portfolio,
                data,
                start + timedelta(seconds=seconds),
            )

            result = saved_result(db_session, failed)

            assert availability_alert(result) is not None
            assert alert_for(result, unavailable).observed_value == (
                len(position.legs)
            )
            assert result.completeness.state_for(proximity) == (
                EvaluationState.UNAVAILABLE
            )

            assert_retained(
                db_session, proximity, original, lifecycle_id
            )

            db_session.rollback()

    recovered = cycle(
        db_session,
        portfolio,
        data,
        start + timedelta(seconds=4),
    )

    result = saved_result(db_session, recovered)

    assert availability_alert(result) is None
    assert result.completeness.can_resolve(unavailable)

    observation = observation_for(db_session, proximity)
    assert observation.snapshot_id == recovered.snapshot_id

    lifecycle = lifecycle_for(db_session, proximity)
    assert lifecycle.id == lifecycle_id
    assert lifecycle.status == AlertLifecycleStatus.ACKNOWLEDGED


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_disappearing_expired_position_is_not_reconciled(
    db_session, strategy
):
    portfolio, data = make_portfolio(strategy)
    position = portfolio.positions[0]

    key = expiration_key(position, RECONCILIATION)

    original = cycle(db_session, portfolio, data, CUTOFF)

    lifecycle_id = acknowledge(
        db_session, key, CUTOFF
    )

    empty = Portfolio(positions=())

    for seconds in (1, 2, 3):
        missing = cycle(
            db_session,
            empty,
            {},
            CUTOFF + timedelta(seconds=seconds),
        )

        result = saved_result(db_session, missing)

        assert alert_for(result, key) is None
        assert not result.completeness.can_resolve(key)
        assert not changes_for(missing, key)

        assert_retained(
            db_session, key, original, lifecycle_id
        )

        db_session.rollback()

    returned = cycle(
        db_session,
        portfolio,
        data,
        CUTOFF + timedelta(seconds=4),
    )

    result = saved_result(db_session, returned)

    assert alert_for(result, key).observed_value == (
        len(position.legs)
    )

    lifecycle = lifecycle_for(db_session, key)
    assert lifecycle.id == lifecycle_id
    assert lifecycle.status == AlertLifecycleStatus.ACKNOWLEDGED

    observation = observation_for(db_session, key)
    assert observation.snapshot_id == returned.snapshot_id

    assert not changes_for(returned, key)


@pytest.mark.parametrize("strategy", VERTICALS)
@pytest.mark.parametrize("leg_index", (0, 1))
def test_incomplete_reconciliation_count_cannot_improve(
    db_session, strategy, leg_index
):
    portfolio, data = make_portfolio(strategy)
    position = portfolio.positions[0]

    key = expiration_key(position, RECONCILIATION)
    unavailable = expiration_key(position, UNAVAILABLE)

    original = cycle(db_session, portfolio, data, CUTOFF)

    result = saved_result(db_session, original)
    assert alert_for(result, key).observed_value == 2

    lifecycle_id = acknowledge(
        db_session, key, CUTOFF
    )

    incomplete = remove_leg_metadata(portfolio, leg_index)

    for seconds in (1, 2, 3):
        failed = cycle(
            db_session,
            incomplete,
            data,
            CUTOFF + timedelta(seconds=seconds),
        )

        result = saved_result(db_session, failed)

        assert alert_for(result, key).observed_value == 1
        assert alert_for(result, unavailable).observed_value == 1
        assert result.completeness.state_for(key) == (
            EvaluationState.UNAVAILABLE
        )

        assert not changes_for(failed, key)

        assert_retained(
            db_session, key, original, lifecycle_id
        )

        observation = observation_for(db_session, key)
        assert observation.alert.observed_value == 2

        db_session.rollback()

    recovered = cycle(
        db_session,
        portfolio,
        data,
        CUTOFF + timedelta(seconds=4),
    )

    result = saved_result(db_session, recovered)

    assert alert_for(result, key).observed_value == 2
    assert result.completeness.was_evaluated(key)
    assert not result.completeness.can_resolve(key)
    assert result.completeness.can_resolve(unavailable)

    assert not changes_for(recovered, key)

    observation = observation_for(db_session, key)
    assert observation.snapshot_id == recovered.snapshot_id

    lifecycle = lifecycle_for(db_session, key)
    assert lifecycle.id == lifecycle_id
    assert lifecycle.status == AlertLifecycleStatus.ACKNOWLEDGED


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_mixed_expiration_portfolio_monitoring(
    db_session, strategy
):
    expired, expired_data = make_portfolio(strategy)

    active, active_data = make_portfolio(
        "long_call",
        expiration=date(2026, 12, 18),
    )

    legacy = replace(
        expired.positions[0],
        position_id="LEGACY",
        legs=tuple(
            replace(leg, contract=None)
            for leg in expired.positions[0].legs
        ),
    )

    portfolio = Portfolio(
        positions=(
            expired.positions[0],
            active.positions[0],
            legacy,
        ),
    )

    data = {**expired_data, **active_data}

    persisted = cycle(
        db_session,
        portfolio,
        data,
        CUTOFF,
    )

    result = saved_result(db_session, persisted)

    assert availability_alert(result) is not None

    expired_key = expiration_key(
        expired.positions[0], RECONCILIATION
    )
    active_key = expiration_key(
        active.positions[0], PROXIMITY
    )
    legacy_key = expiration_key(legacy, UNAVAILABLE)

    assert alert_for(result, expired_key).observed_value == (
        len(expired.positions[0].legs)
    )

    assert alert_for(result, legacy_key).observed_value == (
        len(legacy.legs)
    )

    assert alert_for(result, active_key) is None
    assert result.completeness.can_resolve(active_key)
    assert not result.completeness.can_resolve(expired_key)

    expiration_alerts = {
        identity(alert)
        for alert in result.alerts
        if alert.category.value == "expiration"
    }

    assert expiration_alerts == {expired_key, legacy_key}


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_early_close_transactional_transition(
    db_session, strategy
):
    expiration = date(2026, 11, 27)

    cutoff = datetime(
        2026, 11, 27, 18,
        tzinfo=timezone.utc,
    )

    portfolio, data = make_portfolio(
        strategy,
        expiration=expiration,
    )

    position = portfolio.positions[0]

    proximity = expiration_key(position, PROXIMITY)
    reconciliation = expiration_key(position, RECONCILIATION)

    before = cycle(
        db_session,
        portfolio,
        data,
        cutoff - timedelta(microseconds=1),
    )

    result = saved_result(db_session, before)

    alert = alert_for(result, proximity)

    assert alert is not None
    assert alert.severity == AlertSeverity.CRITICAL
    assert alert.observed_value == 0.000001
    assert alert_for(result, reconciliation) is None

    db_session.rollback()

    at_cutoff = cycle(
        db_session,
        portfolio,
        data,
        cutoff,
    )

    result = saved_result(db_session, at_cutoff)

    alert = alert_for(result, reconciliation)

    assert alert is not None
    assert alert.severity == AlertSeverity.CRITICAL
    assert alert.observed_value == len(position.legs)
    assert alert.created_at == cutoff

    assert availability_alert(result) is not None
    assert alert_for(result, proximity) is None
    assert result.completeness.can_resolve(proximity)
    assert not result.completeness.can_resolve(reconciliation)

    changes = changes_for(at_cutoff, proximity)
    assert len(changes) == 1
    assert changes[0].change_type == AlertChangeType.RESOLVED

    changes = changes_for(at_cutoff, reconciliation)
    assert len(changes) == 1
    assert changes[0].change_type == AlertChangeType.NEW
