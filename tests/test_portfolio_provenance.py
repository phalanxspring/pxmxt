"""Permanent portfolio provenance and monitoring regression."""

from dataclasses import replace
from datetime import timedelta, timezone

import pytest

from app.analytics.portfolio import Portfolio
from app.analytics.portfolio_provenance import (
    portfolio_fingerprint,
    validate_portfolio_fingerprint,
)
from app.analytics.portfolio_risk_report import (
    build_portfolio_risk_report,
)
from app.monitoring.change_detection import (
    compare_monitoring_snapshots,
)
from app.monitoring.completeness import EvaluationState

from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
)
from tests.test_unified_monitoring import (
    assessment_for,
    combine,
    identity,
)
from tests.test_monitoring_availability import (
    KEY as AVAILABILITY_KEY,
    availability_alert,
)
from tests.test_financial_evidence_authorization import (
    SCOPES,
    configured_report,
    set_observation,
)


def expiration_signature(result):
    return tuple(
        (
            identity(alert),
            alert.severity,
            alert.observed_value,
            alert.threshold_value,
            alert.message,
        )
        for alert in result.alerts
        if alert.category.value == "expiration"
    )


def expiration_evidence(result):
    return tuple(
        item
        for item in result.completeness.evidence
        if item.alert_key[0] == "expiration"
    )


def replace_first_leg(portfolio, **changes):
    position = portfolio.positions[0]

    return replace(
        portfolio,
        positions=(
            replace(
                position,
                legs=(
                    replace(position.legs[0], **changes),
                    *position.legs[1:],
                ),
            ),
            *portfolio.positions[1:],
        ),
    )


def assert_financial_excluded(
    assessment,
    report,
    diagnostic,
):
    baseline = combine(assessment)
    result = combine(assessment, report)

    alert = availability_alert(result)

    assert alert is not None
    assert alert.severity.value == "critical"
    assert diagnostic in alert.message

    assert not result.completeness.can_resolve(
        AVAILABILITY_KEY
    )

    assert expiration_signature(result) == (
        expiration_signature(baseline)
    )

    assert expiration_evidence(result) == (
        expiration_evidence(baseline)
    )

    assert [
        identity(alert)
        for alert in result.alerts
        if alert.category.value != "expiration"
    ] == [AVAILABILITY_KEY]

    assert [
        item.alert_key
        for item in result.completeness.evidence
        if item.alert_key[0] != "expiration"
    ] == [AVAILABILITY_KEY]

    return result


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize(
    "mode",
    (
        "matching",
        "missing_financial",
        "missing_expiration",
        "missing_both",
        "different_holdings",
    ),
)
def test_strategy_dte_provenance(strategy, dte, mode):
    portfolio, market_data = make_portfolio(strategy)

    timestamp = CUTOFF - timedelta(
        days=dte,
        minutes=15,
    )

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        evaluated_at=timestamp,
        limits=permissive_limits(
            max_gross_gamma=100.0,
        ),
    )

    assessment = assessment_for(
        portfolio,
        timestamp,
    )

    expected = portfolio_fingerprint(portfolio)

    assert report.portfolio_fingerprint == expected
    assert assessment.portfolio_fingerprint == expected

    if mode == "matching":
        result = combine(assessment, report)

        assert availability_alert(result) is None
        assert result.completeness.can_resolve(
            AVAILABILITY_KEY
        )
        return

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

        assert assessment.portfolio_fingerprint != expected

        diagnostic = "Portfolio provenance mismatch"

    else:
        diagnostic = "Portfolio provenance unavailable"

    assert_financial_excluded(
        assessment,
        report,
        diagnostic,
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize(
    "field",
    (
        "quantity",
        "entry_price",
        "side",
        "contract",
        "position_id",
        "strategy",
    ),
)
def test_fingerprint_detects_holdings_changes(strategy, field):
    portfolio, _ = make_portfolio(strategy)

    position = portfolio.positions[0]
    leg = position.legs[0]

    if field == "position_id":
        changed = replace(
            portfolio,
            positions=(
                replace(
                    position,
                    position_id=position.position_id + "-changed",
                ),
            ),
        )

    elif field == "strategy":
        changed = replace(
            portfolio,
            positions=(
                replace(
                    position,
                    strategy=position.strategy + "_changed",
                ),
            ),
        )

    else:
        value = {
            "quantity": leg.quantity + 1,
            "entry_price": leg.entry_price + 0.01,
            "side": "short" if leg.side == "long" else "long",
            "contract": None,
        }[field]

        changed = replace_first_leg(
            portfolio,
            **{field: value},
        )

    assert portfolio_fingerprint(changed) != (
        portfolio_fingerprint(portfolio)
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_position_order_independence(strategy):
    portfolio, _ = make_portfolio(strategy)

    first = portfolio.positions[0]

    second = replace(
        first,
        position_id=first.position_id + "-second",
    )

    forward = Portfolio(
        positions=(first, second),
    )

    reverse = Portfolio(
        positions=(second, first),
    )

    assert portfolio_fingerprint(forward) == (
        portfolio_fingerprint(reverse)
    )


@pytest.mark.parametrize(
    "strategy",
    ("bull_put", "bear_call", "bull_call", "bear_put"),
)
def test_leg_order_preserved(strategy):
    portfolio, _ = make_portfolio(strategy)

    position = portfolio.positions[0]

    changed = replace(
        portfolio,
        positions=(
            replace(
                position,
                legs=tuple(reversed(position.legs)),
            ),
        ),
    )

    assert portfolio_fingerprint(changed) != (
        portfolio_fingerprint(portfolio)
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_numeric_representation_equivalence(strategy):
    portfolio, _ = make_portfolio(strategy)

    first = replace_first_leg(
        portfolio,
        entry_price=0,
    )

    second = replace_first_leg(
        portfolio,
        entry_price=-0.0,
    )

    third = replace_first_leg(
        portfolio,
        entry_price=0.0,
    )

    assert portfolio_fingerprint(first) == (
        portfolio_fingerprint(second)
    )

    assert portfolio_fingerprint(first) == (
        portfolio_fingerprint(third)
    )


@pytest.mark.parametrize(
    "value",
    (
        "",
        " ",
        "v1:",
        "v1:" + "a" * 63,
        "v1:" + "a" * 65,
        "v1:" + "A" * 64,
        "v1:" + "g" * 64,
        "v2:" + "a" * 64,
        "v0:" + "a" * 64,
        "a" * 64,
        " v1:" + "a" * 64,
        "v1:" + "a" * 64 + " ",
        "v1:" + "a" * 64 + "\\n",
    ),
)
def test_invalid_fingerprint_format(value):
    with pytest.raises(ValueError):
        validate_portfolio_fingerprint(value)


@pytest.mark.parametrize(
    "value",
    (True, False, 0, 1, 1.0, (), [], {}, b"fingerprint"),
)
def test_invalid_fingerprint_type(value):
    with pytest.raises(TypeError):
        validate_portfolio_fingerprint(value)


def test_missing_fingerprint_compatible():
    assert validate_portfolio_fingerprint(None) is None


def test_empty_portfolio():
    portfolio = Portfolio(positions=())

    timestamp = CUTOFF - timedelta(minutes=15)

    report = build_portfolio_risk_report(
        portfolio,
        market_data={},
        evaluated_at=timestamp,
    )

    assessment = assessment_for(
        portfolio,
        timestamp,
    )

    expected = portfolio_fingerprint(portfolio)

    assert report.portfolio_fingerprint == expected
    assert assessment.portfolio_fingerprint == expected

    result = combine(assessment, report)

    assert availability_alert(result) is None
    assert result.completeness.can_resolve(
        AVAILABILITY_KEY
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_expiration_provenance_survives_cutoff(strategy):
    portfolio, _ = make_portfolio(strategy)

    expected = portfolio_fingerprint(portfolio)

    for offset in (-1, 0, 1, 3600):
        assessment = assessment_for(
            portfolio,
            CUTOFF + timedelta(seconds=offset),
        )

        assert assessment.portfolio_fingerprint == expected

        result = combine(assessment)

        assert availability_alert(result) is not None

        if offset >= 0:
            assert any(
                alert.metric
                == "Expiration reconciliation required"
                for alert in result.alerts
            )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_unavailable_contract_timing_provenance(strategy):
    portfolio, _ = make_portfolio(strategy)

    changed = replace_first_leg(
        portfolio,
        contract=None,
    )

    assessment = assessment_for(
        changed,
        CUTOFF - timedelta(minutes=15),
    )

    assert assessment.portfolio_fingerprint == (
        portfolio_fingerprint(changed)
    )

    assert assessment.unavailable_leg_count == 1

    assert assessment.portfolio_fingerprint != (
        portfolio_fingerprint(portfolio)
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("scope", SCOPES)
@pytest.mark.parametrize(
    "mode",
    (
        "missing_financial",
        "missing_expiration",
        "missing_both",
        "different_holdings",
    ),
)
def test_unverified_report_cannot_clear_existing_alert(
    strategy,
    scope,
    mode,
):
    portfolio, market_data = make_portfolio(strategy)

    previous_at = CUTOFF - timedelta(minutes=17)
    current_at = CUTOFF - timedelta(minutes=16)
    recovery_at = CUTOFF - timedelta(minutes=15)

    report, check_identity = configured_report(
        portfolio,
        market_data,
        previous_at,
        scope,
    )

    key = ("greek_exposure", *check_identity)

    previous = combine(
        assessment_for(portfolio, previous_at),
        set_observation(
            report,
            check_identity,
            "BREACH",
            120.0,
        ),
    )

    assert any(
        identity(alert) == key
        for alert in previous.alerts
    )

    report, current_identity = configured_report(
        portfolio,
        market_data,
        current_at,
        scope,
    )

    assert current_identity == check_identity

    report = set_observation(
        report,
        check_identity,
        "PASS",
        0.0,
    )

    assessment = assessment_for(
        portfolio,
        current_at,
    )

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
            current_at,
        )

        diagnostic = "Portfolio provenance mismatch"

    else:
        diagnostic = "Portfolio provenance unavailable"

    current = assert_financial_excluded(
        assessment,
        report,
        diagnostic,
    )

    assert current.completeness.state_for(key) == (
        EvaluationState.NOT_EVALUATED
    )

    assert not current.completeness.can_resolve(key)

    changes = compare_monitoring_snapshots(
        previous,
        current,
    )

    assert not any(
        change.alert_key == key
        for change in changes.changes
    )

    recovery_report, recovery_identity = configured_report(
        portfolio,
        market_data,
        recovery_at,
        scope,
    )

    assert recovery_identity == check_identity

    recovery = combine(
        assessment_for(portfolio, recovery_at),
        set_observation(
            recovery_report,
            check_identity,
            "PASS",
            0.0,
        ),
    )

    assert recovery.completeness.can_resolve(key)

    assert recovery.completeness.can_resolve(
        AVAILABILITY_KEY
    )

    assert availability_alert(recovery) is None

    recovery_changes = compare_monitoring_snapshots(
        current,
        recovery,
    )

    assert any(
        change.alert_key == AVAILABILITY_KEY
        and change.change_type.value == "resolved"
        for change in recovery_changes.changes
    )

    # Historical financial observations are recovered by the
    # transactional monitoring service, not by a comparison
    # of two snapshots lacking the original observation.


def test_timestamp_mismatch_precedes_provenance():
    portfolio, market_data = make_portfolio("long_call")

    timestamp = CUTOFF - timedelta(minutes=15)

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        evaluated_at=timestamp,
    )

    assessment = assessment_for(
        portfolio,
        timestamp + timedelta(seconds=1),
    )

    with pytest.raises(ValueError, match="timestamp mismatch"):
        combine(
            assessment,
            replace(report, portfolio_fingerprint=None),
        )


def test_equivalent_timezone_instants():
    portfolio, market_data = make_portfolio("long_call")

    timestamp = CUTOFF - timedelta(minutes=15)

    local_timestamp = timestamp.astimezone(
        timezone(timedelta(hours=-10))
    )

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        evaluated_at=local_timestamp,
    )

    assessment = assessment_for(
        portfolio,
        timestamp,
    )

    result = combine(assessment, report)

    assert result.evaluated_at == timestamp
    assert availability_alert(result) is None
