"""Application-level portfolio monitoring regression."""

from dataclasses import replace
from datetime import timedelta, timezone

import pytest
from sqlalchemy import event, select, text

from app.analytics.portfolio_risk_report import GreekExposureLimits
from app.database.models import (
    MonitoringSnapshotRecord,
    MonitoringEvaluationEvidenceRecord,
    PortfolioAlertRecord,
    PortfolioAlertChangeRecord,
    PortfolioAlertLifecycleRecord,
)
from app.database.repositories.monitoring import (
    get_monitoring_snapshot,
    get_latest_monitoring_snapshot,
)
from app.database.repositories.lifecycle import acknowledge_alert
from app.database.services import monitoring as persistence
from app.monitoring.models import (
    AlertChangeType,
    AlertLifecycleStatus,
)
from app.services import portfolio_monitoring as service

from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
)
from tests.test_monitoring_availability import (
    KEY as AVAILABILITY_KEY,
    availability_alert,
)
from tests.test_unified_monitoring import identity
from tests.test_transactional_portfolio_provenance import (
    observation_for,
    lifecycle_for,
    changes_for,
)


SCOPES = ("portfolio", "underlying", "position")

MODELS = (
    MonitoringSnapshotRecord,
    MonitoringEvaluationEvidenceRecord,
    PortfolioAlertRecord,
    PortfolioAlertChangeRecord,
    PortfolioAlertLifecycleRecord,
)


def stored_counts(session):
    return tuple(
        len(session.scalars(select(model)).all())
        for model in MODELS
    )


def gamma_limits(portfolio, scope, threshold):
    position = portfolio.positions[0]

    if scope == "portfolio":
        return (
            permissive_limits(max_gross_gamma=threshold),
            ("greek_exposure", "Gross gamma", "", ""),
        )

    if scope == "underlying":
        return (
            permissive_limits(
                default_underlying_greek_limits=GreekExposureLimits(
                    max_gross_gamma=threshold,
                ),
            ),
            (
                "greek_exposure",
                "Gross gamma",
                position.underlying_symbol,
                "",
            ),
        )

    return (
        permissive_limits(
            default_position_greek_limits=GreekExposureLimits(
                max_gross_gamma=threshold,
            ),
        ),
        (
            "greek_exposure",
            "Gross gamma",
            position.underlying_symbol,
            position.position_id,
        ),
    )


def run(session, portfolio, market_data, timestamp, limits=None):
    return service.run_portfolio_monitoring_cycle(
        session,
        portfolio,
        market_data=market_data,
        evaluated_at=timestamp,
        limits=limits,
    )


def saved_result(session, cycle):
    result = get_monitoring_snapshot(
        session,
        cycle.snapshot_id,
    )

    assert result is not None
    assert result.completeness is not None
    return result


def without_metadata(portfolio):
    return replace(
        portfolio,
        positions=tuple(
            replace(
                position,
                legs=tuple(
                    replace(leg, contract=None)
                    for leg in position.legs
                ),
            )
            for position in portfolio.positions
        ),
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", range(8))
def test_normal_application_cycle(db_session, strategy, dte):
    portfolio, market_data = make_portfolio(strategy)

    timestamp = CUTOFF - timedelta(
        days=dte,
        minutes=30,
    )

    cycle = run(
        db_session,
        portfolio,
        market_data,
        timestamp,
        permissive_limits(),
    )

    assert not db_session.in_transaction()
    assert cycle.snapshot_id > 0
    assert cycle.change_report is None
    assert cycle.saved_change_count == 0

    result = saved_result(db_session, cycle)

    assert result.evaluated_at == timestamp
    assert result.evaluated_at.tzinfo == timezone.utc
    assert availability_alert(result) is None
    assert result.completeness.can_resolve(AVAILABILITY_KEY)

    assert all(
        alert.created_at == timestamp
        for alert in result.alerts
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize("failure", ("market_data", "metadata"))
def test_recoverable_application_failure(
    db_session,
    strategy,
    dte,
    failure,
):
    portfolio, market_data = make_portfolio(strategy)

    timestamp = CUTOFF - timedelta(
        days=dte,
        minutes=30,
    )

    if failure == "market_data":
        market_data = {}
    else:
        portfolio = without_metadata(portfolio)

    cycle = run(
        db_session,
        portfolio,
        market_data,
        timestamp,
        permissive_limits(),
    )

    assert not db_session.in_transaction()

    result = saved_result(db_session, cycle)
    alert = availability_alert(result)

    assert alert is not None
    assert alert.severity.value == "critical"
    assert alert.created_at == timestamp

    assert result.completeness.was_evaluated(AVAILABILITY_KEY)
    assert not result.completeness.can_resolve(AVAILABILITY_KEY)

    assert not any(
        item.category.value == "greek_exposure"
        for item in result.alerts
    )

    if failure == "metadata":
        timing_alert, = [
            item for item in result.alerts
            if item.metric == "Expiration timing unavailable"
        ]

        assert timing_alert.observed_value == len(
            portfolio.positions[0].legs
        )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize("scope", SCOPES)
def test_acknowledged_risk_survives_failure_and_recovery(
    db_session,
    strategy,
    dte,
    scope,
):
    portfolio, market_data = make_portfolio(strategy)

    initial_at = CUTOFF - timedelta(
        days=dte,
        minutes=30,
    )

    limits, key = gamma_limits(portfolio, scope, 0.0)

    first = run(
        db_session,
        portfolio,
        market_data,
        initial_at,
        limits,
    )

    original = observation_for(db_session, key)
    lifecycle = lifecycle_for(db_session, key)

    assert original.snapshot_id == first.snapshot_id
    assert original.alert.severity.value == "critical"
    assert original.alert.observed_value > 0

    acknowledged_at = initial_at + timedelta(seconds=1)

    acknowledge_alert(
        db_session,
        lifecycle.id,
        "application-regression",
        acknowledged_at=acknowledged_at,
    )

    db_session.commit()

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

        assert availability_alert(result) is not None
        assert not result.completeness.can_resolve(key)
        assert changes_for(failed, key) == []

        retained = lifecycle_for(db_session, key)

        assert retained.id == lifecycle.id
        assert retained.status == AlertLifecycleStatus.ACKNOWLEDGED
        assert retained.last_seen_at == initial_at
        assert retained.resolved_at is None
        assert retained.acknowledged_at == acknowledged_at

        observation = observation_for(db_session, key)

        assert observation.snapshot_id == first.snapshot_id
        assert observation.alert == original.alert

        db_session.rollback()

    recovery_at = initial_at + timedelta(minutes=4)

    relaxed_limits, recovery_key = gamma_limits(
        portfolio,
        scope,
        1e100,
    )

    assert recovery_key == key

    recovered = run(
        db_session,
        portfolio,
        market_data,
        recovery_at,
        relaxed_limits,
    )

    result = saved_result(db_session, recovered)

    assert availability_alert(result) is None
    assert result.completeness.can_resolve(key)

    change, = changes_for(recovered, key)

    assert change.change_type == AlertChangeType.RESOLVED
    assert change.previous_alert == original.alert
    assert change.current_alert is None

    row, = [
        item
        for item in db_session.scalars(
            select(PortfolioAlertChangeRecord).where(
                PortfolioAlertChangeRecord.current_snapshot_id
                == recovered.snapshot_id
            )
        ).all()
        if tuple(item.alert_key) == key
    ]

    assert row.previous_snapshot_id == failed.snapshot_id
    assert row.previous_observation_snapshot_id == first.snapshot_id

    resolved = lifecycle_for(db_session, key)

    assert resolved.id == lifecycle.id
    assert resolved.status == AlertLifecycleStatus.RESOLVED
    assert resolved.resolved_at == recovery_at
    assert resolved.last_seen_at == initial_at
    assert resolved.acknowledged_at == acknowledged_at
    assert resolved.acknowledged_by == "application-regression"

    availability = lifecycle_for(db_session, AVAILABILITY_KEY)

    assert availability.status == AlertLifecycleStatus.RESOLVED


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_expiration_crossing_persists_reconciliation(
    db_session,
    strategy,
):
    portfolio, market_data = make_portfolio(strategy)

    limits, key = gamma_limits(portfolio, "portfolio", 0.0)

    initial_at = CUTOFF - timedelta(seconds=1)

    first = run(
        db_session,
        portfolio,
        market_data,
        initial_at,
        limits,
    )

    original = observation_for(db_session, key)
    db_session.rollback()

    position = portfolio.positions[0]

    reconciliation_key = (
        "expiration",
        "Expiration reconciliation required",
        position.underlying_symbol,
        position.position_id,
    )

    for offset in (0, 1, 3600):
        timestamp = CUTOFF + timedelta(seconds=offset)

        cycle = run(
            db_session,
            portfolio,
            market_data,
            timestamp,
            limits,
        )

        result = saved_result(db_session, cycle)

        assert availability_alert(result) is not None

        alert, = [
            item for item in result.alerts
            if identity(item) == reconciliation_key
        ]

        assert alert.severity.value == "critical"
        assert alert.observed_value == len(position.legs)
        assert alert.created_at == timestamp

        assert not result.completeness.can_resolve(key)
        assert not result.completeness.can_resolve(
            reconciliation_key
        )

        assert changes_for(cycle, key) == []

        retained = observation_for(db_session, key)

        assert retained.snapshot_id == first.snapshot_id
        assert retained.alert == original.alert

        lifecycle = lifecycle_for(
            db_session,
            reconciliation_key,
        )

        assert lifecycle.first_seen_at == CUTOFF
        assert lifecycle.last_seen_at == timestamp
        assert lifecycle.resolved_at is None

        db_session.rollback()


@pytest.mark.parametrize(
    "failure_point",
    (
        "save_monitoring_snapshot",
        "save_alert_changes",
        "sync_alert_lifecycle",
    ),
)
@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_application_transaction_rollback(
    db_session,
    monkeypatch,
    strategy,
    failure_point,
):
    portfolio, market_data = make_portfolio(strategy)

    initial_at = CUTOFF - timedelta(minutes=30)
    next_at = initial_at + timedelta(minutes=1)

    first = run(
        db_session,
        portfolio,
        market_data,
        initial_at,
        permissive_limits(),
    )

    baseline = stored_counts(db_session)
    db_session.rollback()

    original_function = getattr(persistence, failure_point)

    def fail_after_write(*args, **kwargs):
        original_function(*args, **kwargs)
        raise RuntimeError("Injected application persistence failure")

    with monkeypatch.context() as patch:
        patch.setattr(
            persistence,
            failure_point,
            fail_after_write,
        )

        with pytest.raises(
            RuntimeError,
            match="Injected application persistence failure",
        ):
            run(
                db_session,
                portfolio,
                {},
                next_at,
                permissive_limits(),
            )

    assert not db_session.in_transaction()
    assert stored_counts(db_session) == baseline

    latest_id, latest = get_latest_monitoring_snapshot(
        db_session
    )

    assert latest_id == first.snapshot_id
    assert latest.evaluated_at == initial_at

    db_session.rollback()

    retried = run(
        db_session,
        portfolio,
        {},
        next_at,
        permissive_limits(),
    )

    assert retried.snapshot_id != first.snapshot_id

    result = saved_result(db_session, retried)

    assert availability_alert(result) is not None


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("offset", (-1, 0))
def test_application_rejects_nonincreasing_timestamp(
    db_session,
    strategy,
    offset,
):
    portfolio, market_data = make_portfolio(strategy)
    timestamp = CUTOFF - timedelta(minutes=30)

    run(
        db_session,
        portfolio,
        market_data,
        timestamp,
        permissive_limits(),
    )

    baseline = stored_counts(db_session)
    db_session.rollback()

    with pytest.raises(
        ValueError,
        match="current snapshot must be later",
    ):
        run(
            db_session,
            portfolio,
            market_data,
            timestamp + timedelta(seconds=offset),
            permissive_limits(),
        )

    assert not db_session.in_transaction()
    assert stored_counts(db_session) == baseline


def test_active_transaction_rejected_before_valuation(
    db_session,
    monkeypatch,
):
    portfolio, market_data = make_portfolio("long_call")

    def unexpected_evaluation(*args, **kwargs):
        pytest.fail("Valuation must not start")

    monkeypatch.setattr(
        service,
        "evaluate_portfolio_monitoring",
        unexpected_evaluation,
    )

    db_session.execute(text("SELECT 1"))

    with pytest.raises(
        ValueError,
        match="without an active transaction",
    ):
        run(
            db_session,
            portfolio,
            market_data,
            CUTOFF - timedelta(minutes=30),
        )

    assert db_session.in_transaction()
    db_session.rollback()


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_valuation_precedes_database_write_lock(
    db_session,
    test_engine,
    monkeypatch,
    strategy,
):
    portfolio, market_data = make_portfolio(strategy)

    sequence = []
    original = service.evaluate_portfolio_monitoring

    def evaluate(*args, **kwargs):
        assert not db_session.in_transaction()

        sequence.append("evaluation-start")

        result = original(*args, **kwargs)

        assert not db_session.in_transaction()
        sequence.append("evaluation-complete")

        return result

    def capture_sql(
        connection,
        cursor,
        statement,
        parameters,
        context,
        executemany,
    ):
        sequence.append(statement.strip().upper())

    monkeypatch.setattr(
        service,
        "evaluate_portfolio_monitoring",
        evaluate,
    )

    event.listen(
        test_engine,
        "before_cursor_execute",
        capture_sql,
    )

    try:
        run(
            db_session,
            portfolio,
            market_data,
            CUTOFF - timedelta(minutes=30),
            permissive_limits(),
        )
    finally:
        event.remove(
            test_engine,
            "before_cursor_execute",
            capture_sql,
        )

    assert sequence[:3] == [
        "evaluation-start",
        "evaluation-complete",
        "BEGIN IMMEDIATE",
    ]


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize(
    "error_type",
    service._RECOVERABLE_FAILURES,
)
def test_typed_failure_is_sanitized_and_persisted(
    db_session,
    monkeypatch,
    strategy,
    error_type,
):
    portfolio, market_data = make_portfolio(strategy)

    marker = "PRIVATE-VALUATION-DATA-REGRESSION"

    def fail(*args, **kwargs):
        raise error_type(marker)

    monkeypatch.setattr(
        service,
        "build_portfolio_risk_report",
        fail,
    )

    cycle = run(
        db_session,
        portfolio,
        market_data,
        CUTOFF - timedelta(minutes=30),
        permissive_limits(),
    )

    result = saved_result(db_session, cycle)

    assert availability_alert(result) is not None
    assert marker not in repr(result)

    assert any(
        alert.category.value == "expiration"
        for alert in result.alerts
    )


@pytest.mark.parametrize(
    "error_type",
    (ValueError, RuntimeError, TypeError, AssertionError),
)
@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_unexpected_failure_never_persists(
    db_session,
    monkeypatch,
    strategy,
    error_type,
):
    portfolio, market_data = make_portfolio(strategy)

    def fail(*args, **kwargs):
        raise error_type("Unexpected regression failure")

    monkeypatch.setattr(
        service,
        "build_portfolio_risk_report",
        fail,
    )

    with pytest.raises(
        error_type,
        match="Unexpected regression failure",
    ):
        run(
            db_session,
            portfolio,
            market_data,
            CUTOFF - timedelta(minutes=30),
            permissive_limits(),
        )

    assert not db_session.in_transaction()
    assert stored_counts(db_session) == (0, 0, 0, 0, 0)
