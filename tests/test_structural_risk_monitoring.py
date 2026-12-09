"""Integrated structural financial risk regression."""

from datetime import timedelta

import pytest

from app.analytics.portfolio_risk_report import (
    RiskObservationState,
    build_portfolio_risk_report,
)
from app.monitoring.change_detection import (
    compare_monitoring_snapshots,
)
from app.monitoring.completeness import EvaluationState
from app.monitoring.orchestration import (
    build_unified_monitoring_result,
)

from tests.test_monitoring_availability import (
    KEY as AVAILABILITY_KEY,
    availability_alert,
)
from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
)
from tests.test_unified_monitoring import (
    assessment_for,
    identity,
)


MONETARY_METRICS = (
    "Total maximum loss",
    "Total capital at risk",
)

UNLIMITED_METRIC = (
    "Unlimited or unquantified position risk"
)

BUYING_POWER_METRIC = "Buying power requirement"


def evaluate(
    strategy,
    timestamp,
    *,
    buying_power_enabled=False,
):
    portfolio, market_data = make_portfolio(strategy)

    limits = permissive_limits(
        max_total_max_loss=1000000.0,
        max_total_capital_at_risk=1000000.0,
        max_buying_power_requirement=(
            1000000.0
            if buying_power_enabled
            else None
        ),
    )

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        evaluated_at=timestamp,
        limits=limits,
    )

    assessment = assessment_for(
        portfolio,
        timestamp,
    )

    assert report.portfolio_fingerprint is not None

    assert (
        report.portfolio_fingerprint
        == assessment.portfolio_fingerprint
    )

    assert report.has_complete_check_coverage

    result = build_unified_monitoring_result(
        evaluated_at=timestamp,
        expiration_assessment=assessment,
        risk_report=report,
    )

    checks = {
        check.metric: check
        for check in report.checks
    }

    alerts = {
        identity(alert): alert
        for alert in result.alerts
    }

    return report, result, checks, alerts


@pytest.mark.parametrize(
    "strategy",
    tuple(STRATEGIES),
)
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize(
    "buying_power_enabled",
    (False, True),
)
def test_structural_risk_strategy_dte_matrix(
    strategy,
    dte,
    buying_power_enabled,
):
    timestamp = CUTOFF - timedelta(
        days=dte,
        minutes=30,
    )

    report, result, checks, alerts = evaluate(
        strategy,
        timestamp,
        buying_power_enabled=buying_power_enabled,
    )

    unlimited = strategy == "short_call"

    assert result.evaluated_at == timestamp

    assert checks[UNLIMITED_METRIC].status == (
        "BREACH" if unlimited else "PASS"
    )

    for metric in MONETARY_METRICS:
        check = checks[metric]

        key = (
            "risk_limit",
            metric,
            "",
            "",
        )

        assert result.completeness.was_evaluated(key)

        if unlimited:
            assert check.observed is None
            assert check.status == "BREACH"

            assert (
                check.effective_observation_state
                == RiskObservationState.STRUCTURALLY_UNBOUNDED
            )

            assert key in alerts
            assert alerts[key].severity.value == "critical"

            assert not result.completeness.can_resolve(key)

        else:
            assert check.observed is not None
            assert check.observed >= 0.0
            assert check.status == "PASS"

            assert (
                check.effective_observation_state
                == RiskObservationState.QUANTIFIED
            )

            assert key not in alerts
            assert result.completeness.can_resolve(key)

    buying_power_key = (
        "risk_limit",
        BUYING_POWER_METRIC,
        "",
        "",
    )

    if buying_power_enabled:
        check = checks[BUYING_POWER_METRIC]

        if unlimited:
            assert check.observed is None
            assert check.status == "BREACH"

            assert (
                check.effective_observation_state
                == RiskObservationState.UNAVAILABLE
            )

            assert (
                result.completeness.state_for(
                    buying_power_key
                )
                == EvaluationState.UNAVAILABLE
            )

            assert buying_power_key in alerts

            assert not result.completeness.can_resolve(
                buying_power_key
            )

        else:
            assert check.observed is not None

            assert (
                check.effective_observation_state
                == RiskObservationState.QUANTIFIED
            )

            assert result.completeness.can_resolve(
                buying_power_key
            )

    else:
        assert BUYING_POWER_METRIC not in checks

        assert (
            result.completeness.state_for(
                buying_power_key
            )
            == EvaluationState.NOT_EVALUATED
        )

    expected_unavailable = (
        unlimited and buying_power_enabled
    )

    assert (
        availability_alert(result) is not None
    ) is expected_unavailable

    assert result.completeness.can_resolve(
        AVAILABILITY_KEY
    ) is not expected_unavailable


@pytest.mark.parametrize("dte", range(8))
def test_structural_breach_survives_availability_recovery(
    dte,
):
    previous_at = CUTOFF - timedelta(
        days=dte,
        minutes=31,
    )

    current_at = previous_at + timedelta(minutes=1)

    _, previous, _, _ = evaluate(
        "short_call",
        previous_at,
        buying_power_enabled=True,
    )

    _, current, _, alerts = evaluate(
        "short_call",
        current_at,
        buying_power_enabled=False,
    )

    assert availability_alert(previous) is not None
    assert availability_alert(current) is None

    changes = compare_monitoring_snapshots(
        previous,
        current,
    )

    resolved = {
        change.alert_key
        for change in changes.changes
        if change.change_type.value == "resolved"
    }

    assert AVAILABILITY_KEY in resolved

    for metric in MONETARY_METRICS:
        key = ("risk_limit", metric, "", "")

        assert key in alerts
        assert key not in resolved

    # Disabling a check does not prove that its
    # previously unavailable observation was resolved.
    assert (
        "risk_limit",
        BUYING_POWER_METRIC,
        "",
        "",
    ) not in resolved
