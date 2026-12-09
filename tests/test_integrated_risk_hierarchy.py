"""Integrated portfolio, underlying and position risk regression."""

import math
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch

import pytest

from app.analytics import portfolio as portfolio_module
from app.analytics.portfolio import Portfolio
from app.analytics.portfolio_risk_report import (
    GreekExposureLimits,
    PositionGreekLimitConfig,
    UnderlyingGreekLimitConfig,
    build_portfolio_risk_report,
)
from app.monitoring.engine import monitor_portfolio_risk
from app.monitoring.change_detection import (
    compare_monitoring_snapshots,
)
from app.monitoring.models import (
    AlertCategory,
    AlertChangeType,
    AlertSeverity,
)
from tests.support.market_quality import standard_contract_metadata
from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
)


METRICS = ("delta", "gamma", "theta", "vega", "rho")

FIELDS = tuple(
    prefix + metric
    for prefix in ("max_abs_", "max_gross_")
    for metric in METRICS
)

NOW = CUTOFF - timedelta(minutes=30)


def all_limits(value):
    return GreekExposureLimits(
        **{field: value for field in FIELDS}
    )


def make_position(strategy, symbol, position_id):
    portfolio, market_data = make_portfolio(strategy)
    position = portfolio.positions[0]

    legs = tuple(
        replace(
            leg,
            underlying_symbol=symbol,
            contract=leg.contract.model_copy(
                update={
                    "underlying_symbol": symbol,
                    "contract_symbol": (
                        leg.contract.contract_symbol.replace(
                            "SPY", symbol, 1
                        )
                    ),
                    "metadata": standard_contract_metadata(symbol),
                }
            ),
        )
        for leg in position.legs
    )

    return (
        replace(
            position,
            position_id=position_id,
            legs=legs,
        ),
        {
            key.replace("SPY|", f"{symbol}|", 1): value
            for key, value in market_data.items()
        },
    )


def make_hierarchy(strategy="long_call"):
    positions = []
    market_data = {}

    for selected, symbol, identity in (
        (strategy, "SPY", "P001"),
        ("long_call", "SPY", "P002"),
        ("long_put", "QQQ", "P003"),
        ("short_put", "QQQ", "P004"),
    ):
        position, data = make_position(
            selected, symbol, identity
        )
        positions.append(position)
        market_data.update(data)

    return Portfolio(positions=tuple(positions)), market_data


def evaluate(portfolio, market_data, now=NOW, **overrides):
    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        evaluated_at=now,
        limits=permissive_limits(**overrides),
    )

    monitoring = monitor_portfolio_risk(
        report,
        evaluated_at=now,
    )

    return report, monitoring


def greek_checks(report):
    return {
        check.identity: check
        for check in report.checks
        if check.metric in {
            f"{label} {metric}"
            for label in ("Absolute", "Gross")
            for metric in METRICS
        }
    }


def greek_alerts(monitoring):
    return {
        (
            alert.metric,
            alert.underlying_symbol or "",
            alert.position_id or "",
        ): alert
        for alert in monitoring.alerts
        if alert.category == AlertCategory.GREEK_EXPOSURE
    }


def zero_configuration():
    return {
        **{field: 0.0 for field in FIELDS},
        "default_underlying_greek_limits": all_limits(0.0),
        "default_position_greek_limits": all_limits(0.0),
    }


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", range(8))
def test_complete_hierarchy_strategy_dte_matrix(strategy, dte):
    portfolio, market_data = make_hierarchy(strategy)
    now = NOW - timedelta(days=dte)

    report, monitoring = evaluate(
        portfolio,
        market_data,
        now,
        **zero_configuration(),
    )

    breakdown = report.greek_breakdown

    assert report.evaluated_at == now
    assert breakdown.evaluated_at == now
    assert monitoring.evaluated_at == now
    assert len(breakdown.position_greeks) == 4
    assert len(breakdown.underlying_greeks) == 2

    checks = greek_checks(report)
    alerts = greek_alerts(monitoring)

    # Ten Greek metrics at each of seven independent scopes.
    assert len(checks) == 70

    groups = [
        (
            "",
            "",
            breakdown.net_greeks,
            breakdown.gross_greeks,
        )
    ]

    groups.extend(
        (
            entry.underlying_symbol,
            "",
            entry.greeks,
            entry.gross_greeks,
        )
        for entry in breakdown.underlying_greeks
    )

    groups.extend(
        (
            entry.underlying_symbol,
            entry.position_id,
            entry.greeks,
            entry.gross_greeks,
        )
        for entry in breakdown.position_greeks
    )

    expected_alerts = set()

    for symbol, position_id, net, gross in groups:
        for metric in METRICS:
            net_value = abs(getattr(net, metric))
            gross_value = getattr(gross, metric)

            assert math.isfinite(net_value)
            assert math.isfinite(gross_value)
            assert gross_value >= 0.0

            assert gross_value >= net_value or math.isclose(
                gross_value,
                net_value,
                rel_tol=1e-12,
                abs_tol=1e-12,
            )

            for label, observed in (
                ("Absolute", net_value),
                ("Gross", gross_value),
            ):
                key = (f"{label} {metric}", symbol, position_id)
                check = checks[key]

                assert check.observed == pytest.approx(observed)
                assert check.limit == 0.0

                if observed > 0.0:
                    assert check.status == "BREACH"
                    expected_alerts.add(key)
                    assert alerts[key].severity == AlertSeverity.CRITICAL
                    assert alerts[key].observed_value == pytest.approx(
                        observed
                    )
                else:
                    assert check.status == "PASS"

    assert set(alerts) == expected_alerts


@pytest.mark.parametrize("metric", METRICS)
def test_exposure_aggregation_across_all_scopes(metric):
    portfolio, market_data = make_hierarchy()

    report, _ = evaluate(portfolio, market_data)
    breakdown = report.greek_breakdown

    for group_name, total in (
        ("greeks", breakdown.net_greeks),
        ("gross_greeks", breakdown.gross_greeks),
    ):
        position_total = math.fsum(
            getattr(getattr(entry, group_name), metric)
            for entry in breakdown.position_greeks
        )

        underlying_total = math.fsum(
            getattr(getattr(entry, group_name), metric)
            for entry in breakdown.underlying_greeks
        )

        expected = getattr(total, metric)

        assert position_total == pytest.approx(
            expected, abs=1e-9
        )
        assert underlying_total == pytest.approx(
            expected, abs=1e-9
        )

        for underlying in breakdown.underlying_greeks:
            subtotal = math.fsum(
                getattr(getattr(entry, group_name), metric)
                for entry in breakdown.position_greeks
                if entry.underlying_symbol
                == underlying.underlying_symbol
            )

            assert subtotal == pytest.approx(
                getattr(getattr(underlying, group_name), metric),
                abs=1e-9,
            )


@pytest.mark.parametrize("option_type", ("call", "put"))
@pytest.mark.parametrize("dte", range(8))
def test_offsetting_positions_preserve_gross_exposure(
    option_type, dte
):
    long_position, market_data = make_position(
        f"long_{option_type}", "SPY", "LONG"
    )
    short_position, short_data = make_position(
        f"short_{option_type}", "SPY", "SHORT"
    )
    market_data.update(short_data)

    portfolio = Portfolio(
        positions=(long_position, short_position)
    )

    report, monitoring = evaluate(
        portfolio,
        market_data,
        NOW - timedelta(days=dte),
        **zero_configuration(),
    )

    breakdown = report.greek_breakdown
    checks = greek_checks(report)
    alerts = greek_alerts(monitoring)

    for metric in METRICS:
        assert getattr(
            breakdown.net_greeks, metric
        ) == pytest.approx(0.0, abs=1e-12)

        assert getattr(
            breakdown.gross_greeks, metric
        ) > 0.0

        for symbol in ("", "SPY"):
            net_key = (f"Absolute {metric}", symbol, "")
            gross_key = (f"Gross {metric}", symbol, "")

            assert checks[net_key].status == "PASS"
            assert net_key not in alerts

            assert checks[gross_key].status == "BREACH"
            assert gross_key in alerts


def test_independent_configuration_precedence():
    portfolio, market_data = make_hierarchy()

    report, _ = evaluate(
        portfolio,
        market_data,
        max_gross_gamma=0.0,
        default_underlying_greek_limits=all_limits(0.0),
        underlying_greek_limits=(
            UnderlyingGreekLimitConfig(
                "SPY",
                GreekExposureLimits(max_abs_delta=0.0),
            ),
        ),
        default_position_greek_limits=all_limits(0.0),
        position_greek_limits=(
            PositionGreekLimitConfig(
                "P001",
                GreekExposureLimits(max_gross_theta=0.0),
            ),
            PositionGreekLimitConfig(
                "P002",
                GreekExposureLimits(),
            ),
        ),
    )

    checks = greek_checks(report)

    assert {
        key for key in checks if key[1:] == ("", "")
    } == {("Gross gamma", "", "")}

    assert {
        key for key in checks if key[1:] == ("SPY", "")
    } == {("Absolute delta", "SPY", "")}

    assert sum(
        key[1:] == ("QQQ", "") for key in checks
    ) == 10

    assert {
        key for key in checks if key[2] == "P001"
    } == {("Gross theta", "SPY", "P001")}

    assert not any(key[2] == "P002" for key in checks)

    for position_id in ("P003", "P004"):
        assert sum(
            key[2] == position_id for key in checks
        ) == 10


@pytest.mark.parametrize("metric", METRICS)
def test_independent_hierarchy_monitoring_transitions(metric):
    portfolio, market_data = make_hierarchy()

    baseline, _ = evaluate(portfolio, market_data)

    field = f"max_gross_{metric}"
    metric_name = f"Gross {metric}"

    positions = {
        entry.position_id: entry
        for entry in baseline.greek_breakdown.position_greeks
    }

    values = {
        identity: getattr(entry.gross_greeks, metric)
        for identity, entry in positions.items()
    }

    assert all(value > 0.0 for value in values.values())

    def configuration(ratios):
        return {
            field: 0.0,
            "warning_threshold_pct": 80.0,
            "default_underlying_greek_limits": (
                GreekExposureLimits(**{field: 0.0})
            ),
            "position_greek_limits": tuple(
                PositionGreekLimitConfig(
                    identity,
                    GreekExposureLimits(
                        **{field: values[identity] * ratio}
                    ),
                )
                for identity, ratio in ratios.items()
            ),
        }

    _, previous = evaluate(
        portfolio,
        market_data,
        NOW,
        **configuration({
            "P001": 1.1,
            "P002": 0.5,
            "P003": 0.5,
            "P004": 2.0,
        }),
    )

    _, current = evaluate(
        portfolio,
        market_data,
        NOW + timedelta(seconds=1),
        **configuration({
            "P001": 0.5,
            "P002": 1.1,
            "P003": 2.0,
            "P004": 0.5,
        }),
    )

    changes = compare_monitoring_snapshots(previous, current)

    position_changes = {
        change.alert_key[3]: change.change_type
        for change in changes.changes
        if change.alert_key[1] == metric_name
        and change.alert_key[3]
    }

    assert position_changes == {
        "P001": AlertChangeType.WORSENED,
        "P002": AlertChangeType.IMPROVED,
        "P003": AlertChangeType.RESOLVED,
        "P004": AlertChangeType.NEW,
    }

    current_alerts = greek_alerts(current)

    for symbol in ("", "SPY", "QQQ"):
        assert (metric_name, symbol, "") in current_alerts


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_hierarchy_does_not_repeat_pricing(strategy):
    portfolio, market_data = make_hierarchy(strategy)

    with patch.object(
        portfolio_module,
        "black_scholes",
        wraps=portfolio_module.black_scholes,
    ) as pricing:
        evaluate(
            portfolio,
            market_data,
            **zero_configuration(),
        )

    assert pricing.call_count == sum(
        len(position.legs)
        for position in portfolio.positions
    )


@pytest.mark.parametrize("dte", (14, 30, 60, 365))
def test_longer_duration_hierarchy_compatibility(dte):
    portfolio, market_data = make_hierarchy()

    report, monitoring = evaluate(
        portfolio,
        market_data,
        NOW - timedelta(days=dte),
        **zero_configuration(),
    )

    assert len(greek_checks(report)) == 70
    assert greek_alerts(monitoring)
    assert report.greek_breakdown is not None
