from dataclasses import replace
from datetime import timedelta

import pytest

from app.analytics import portfolio_risk_report as module
from app.analytics.portfolio import Portfolio
from app.analytics.portfolio_risk_report import (
    GreekExposureLimits,
    PositionGreekLimitConfig,
    build_portfolio_risk_report,
)
from app.monitoring.engine import monitor_portfolio_risk
from app.monitoring.change_detection import (
    compare_monitoring_snapshots,
)
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
    AlertChangeType,
)
from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
)


NOW = CUTOFF - timedelta(minutes=30)

METRICS = (
    "delta",
    "gamma",
    "theta",
    "vega",
    "rho",
)

FIELDS = tuple(
    prefix + metric
    for prefix in ("max_abs_", "max_gross_")
    for metric in METRICS
)


def all_limits(value):
    return GreekExposureLimits(
        **{field: value for field in FIELDS}
    )


def alert_key(alert):
    return (
        alert.category.value,
        alert.metric,
        alert.underlying_symbol or "",
        alert.position_id or "",
    )


def position_alerts(result):
    return tuple(
        alert
        for alert in result.alerts
        if alert.position_id is not None
    )


def evaluate(
    portfolio,
    market_data,
    *,
    timestamp=NOW,
    **overrides,
):
    limits = permissive_limits(**overrides)

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=limits,
        evaluated_at=timestamp,
    )

    result = monitor_portfolio_risk(
        report,
        evaluated_at=timestamp,
    )

    return report, result


def make_two_positions(strategy="long_call"):
    portfolio, market_data = make_portfolio(strategy)

    original = portfolio.positions[0]

    return (
        Portfolio(
            positions=(
                replace(original, position_id="P001"),
                replace(original, position_id="P002"),
            ),
        ),
        market_data,
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", range(8))
def test_position_monitoring_strategy_dte_matrix(
    strategy,
    dte,
):
    portfolio, market_data = make_portfolio(strategy)

    timestamp = CUTOFF - timedelta(
        days=dte,
        minutes=30,
    )

    report, result = evaluate(
        portfolio,
        market_data,
        timestamp=timestamp,
        default_position_greek_limits=all_limits(0.0),
    )

    checks = {
        check.identity: check
        for check in report.checks
        if check.position_id is not None
        and check.status != "PASS"
    }

    alerts = position_alerts(result)

    assert len(checks) == len(alerts)
    assert alerts

    for alert in alerts:
        identity = (
            alert.metric,
            alert.underlying_symbol,
            alert.position_id,
        )

        check = checks[identity]

        assert alert.category == AlertCategory.GREEK_EXPOSURE
        assert alert.severity == AlertSeverity.CRITICAL
        assert alert.observed_value == check.observed
        assert alert.threshold_value == check.limit
        assert alert.created_at == timestamp

        assert (
            f"position={alert.position_id}"
            in alert.message
        )

    assert result.evaluated_at == timestamp

    assert len({
        alert_key(alert)
        for alert in result.alerts
    }) == result.alert_count


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize(
    "ratio,expected_severity",
    (
        (0.50, None),
        (0.90, AlertSeverity.WARNING),
        (1.25, AlertSeverity.CRITICAL),
    ),
)
def test_position_alert_severity(
    field,
    ratio,
    expected_severity,
):
    portfolio, market_data = make_portfolio()

    baseline, _ = evaluate(
        portfolio,
        market_data,
    )

    exposure = baseline.greek_breakdown.position_greeks[0]

    metric = field.rsplit("_", 1)[1]

    values = (
        exposure.gross_greeks
        if field.startswith("max_gross_")
        else exposure.greeks
    )

    observed = abs(getattr(values, metric))

    assert observed > 0

    _, result = evaluate(
        portfolio,
        market_data,
        default_position_greek_limits=GreekExposureLimits(
            **{field: observed / ratio}
        ),
        warning_threshold_pct=80.0,
    )

    alerts = position_alerts(result)

    if expected_severity is None:
        assert alerts == ()
        return

    alert, = alerts

    assert alert.severity == expected_severity
    assert alert.observed_value == pytest.approx(observed)


@pytest.mark.parametrize("metric", METRICS)
@pytest.mark.parametrize("prefix", ("max_abs_", "max_gross_"))
def test_three_level_identity_independence(metric, prefix):
    portfolio, market_data = make_two_positions()

    field = prefix + metric

    configuration = GreekExposureLimits(
        **{field: 0.0}
    )

    _, result = evaluate(
        portfolio,
        market_data,
        default_underlying_greek_limits=configuration,
        default_position_greek_limits=configuration,
        **{field: 0.0},
    )

    label = (
        "Gross"
        if prefix == "max_gross_"
        else "Absolute"
    )

    metric_name = f"{label} {metric}"

    identities = {
        alert_key(alert)[2:]
        for alert in result.alerts
        if alert.metric == metric_name
    }

    assert identities == {
        ("", ""),
        ("SPY", ""),
        ("SPY", "P001"),
        ("SPY", "P002"),
    }


@pytest.mark.parametrize("metric", METRICS)
def test_closed_position_resolves_independently(metric):
    portfolio, market_data = make_two_positions()

    field = f"max_gross_{metric}"

    configuration = GreekExposureLimits(
        **{field: 0.0}
    )

    kwargs = {
        field: 0.0,
        "default_underlying_greek_limits": configuration,
        "default_position_greek_limits": configuration,
    }

    _, previous = evaluate(
        portfolio,
        market_data,
        **kwargs,
    )

    remaining = Portfolio(
        positions=(portfolio.positions[1],),
    )

    _, current = evaluate(
        remaining,
        market_data,
        timestamp=NOW + timedelta(seconds=1),
        **kwargs,
    )

    metric_name = f"Gross {metric}"

    changes = compare_monitoring_snapshots(
        previous,
        current,
    )

    resolved = {
        change.alert_key[2:]
        for change in changes.changes
        if change.alert_key[1] == metric_name
        and change.change_type == AlertChangeType.RESOLVED
    }

    assert resolved == {("SPY", "P001")}

    remaining_identities = {
        alert_key(alert)[2:]
        for alert in current.alerts
        if alert.metric == metric_name
    }

    assert remaining_identities == {
        ("", ""),
        ("SPY", ""),
        ("SPY", "P002"),
    }


@pytest.mark.parametrize("metric", METRICS)
def test_new_position_alert_independent(metric):
    portfolio, market_data = make_two_positions()

    configuration = GreekExposureLimits(
        **{f"max_gross_{metric}": 0.0}
    )

    _, previous = evaluate(
        Portfolio(positions=(portfolio.positions[0],)),
        market_data,
        default_position_greek_limits=configuration,
    )

    _, current = evaluate(
        portfolio,
        market_data,
        timestamp=NOW + timedelta(seconds=1),
        default_position_greek_limits=configuration,
    )

    changes = compare_monitoring_snapshots(
        previous,
        current,
    )

    new_positions = {
        change.alert_key[3]
        for change in changes.changes
        if change.alert_key[1] == f"Gross {metric}"
        and change.change_type == AlertChangeType.NEW
    }

    assert new_positions == {"P002"}


@pytest.mark.parametrize("metric", METRICS)
@pytest.mark.parametrize("direction", ("worsened", "improved"))
def test_position_exposure_changes(metric, direction):
    portfolio, market_data = make_two_positions()

    configuration = GreekExposureLimits(
        **{f"max_gross_{metric}": 0.0}
    )

    _, previous = evaluate(
        portfolio,
        market_data,
        default_position_greek_limits=configuration,
    )

    original = portfolio.positions[0]

    modified = replace(
        original,
        legs=tuple(
            replace(
                leg,
                quantity=(
                    leg.quantity * 4
                    if direction == "worsened"
                    else 1
                ),
            )
            for leg in original.legs
        ),
    )

    updated = Portfolio(
        positions=(modified, portfolio.positions[1]),
    )

    _, current = evaluate(
        updated,
        market_data,
        timestamp=NOW + timedelta(seconds=1),
        default_position_greek_limits=configuration,
    )

    changes = compare_monitoring_snapshots(
        previous,
        current,
    )

    indexed = {
        change.alert_key[3]: change.change_type
        for change in changes.changes
        if change.alert_key[1] == f"Gross {metric}"
        and change.alert_key[3]
    }

    expected = (
        AlertChangeType.WORSENED
        if direction == "worsened"
        else AlertChangeType.IMPROVED
    )

    assert indexed.get("P001") == expected


def test_missing_position_exposure_alerts(monkeypatch):
    portfolio, market_data = make_portfolio()

    original = module.calculate_portfolio_greek_breakdown

    def corrupted(*args, **kwargs):
        return replace(
            original(*args, **kwargs),
            position_greeks=(),
        )

    monkeypatch.setattr(
        module,
        "calculate_portfolio_greek_breakdown",
        corrupted,
    )

    report, result = evaluate(
        portfolio,
        market_data,
        default_position_greek_limits=all_limits(1000000.0),
    )

    alerts = position_alerts(result)

    assert len(alerts) == 10
    assert report.overall_status == "BREACH"

    assert all(
        alert.severity == AlertSeverity.CRITICAL
        and alert.observed_value is None
        and alert.position_id == portfolio.positions[0].position_id
        for alert in alerts
    )


def test_explicit_position_disable():
    portfolio, market_data = make_two_positions()

    _, result = evaluate(
        portfolio,
        market_data,
        default_position_greek_limits=all_limits(0.0),
        position_greek_limits=(
            PositionGreekLimitConfig(
                "P001",
                GreekExposureLimits(),
            ),
        ),
    )

    alerts = position_alerts(result)

    assert alerts

    assert {
        alert.position_id
        for alert in alerts
    } == {"P002"}


def test_exact_position_identity_preserved():
    portfolio, market_data = make_portfolio()

    original = portfolio.positions[0]

    identities = ("P001", "p001", " P001 ")

    portfolio = Portfolio(
        positions=tuple(
            replace(original, position_id=identity)
            for identity in identities
        ),
    )

    _, result = evaluate(
        portfolio,
        market_data,
        default_position_greek_limits=GreekExposureLimits(
            max_gross_gamma=0.0,
        ),
    )

    assert {
        alert.position_id
        for alert in position_alerts(result)
    } == set(identities)


def test_deterministic_position_alert_order():
    portfolio, market_data = make_two_positions()

    kwargs = {
        "default_position_greek_limits": all_limits(0.0),
    }

    _, forward = evaluate(
        portfolio,
        market_data,
        **kwargs,
    )

    _, backward = evaluate(
        Portfolio(
            positions=tuple(reversed(portfolio.positions)),
        ),
        market_data,
        **kwargs,
    )

    assert [
        alert_key(alert)
        for alert in position_alerts(forward)
    ] == [
        alert_key(alert)
        for alert in position_alerts(backward)
    ]


def test_no_position_limits_preserves_legacy_alerts():
    portfolio, market_data = make_portfolio()

    _, result = evaluate(
        portfolio,
        market_data,
    )

    assert position_alerts(result) == ()


@pytest.mark.parametrize("days", (14, 30, 60, 365))
def test_longer_duration_monitoring(days):
    portfolio, market_data = make_portfolio()

    _, result = evaluate(
        portfolio,
        market_data,
        timestamp=CUTOFF - timedelta(days=days),
        default_position_greek_limits=all_limits(0.0),
    )

    assert position_alerts(result)
