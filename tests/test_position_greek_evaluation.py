from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch

import pytest

from app.analytics import portfolio as portfolio_module
from app.analytics import portfolio_risk_report as module

from app.analytics.portfolio import Portfolio

from app.analytics.portfolio_risk_report import (
    GreekExposureLimits,
    PositionGreekLimitConfig,
    build_portfolio_risk_report,
)

from tests.test_portfolio_risk_fractional import (
    CUTOFF,
    STRATEGIES,
    make_portfolio,
    permissive_limits,
)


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

NOW = CUTOFF - timedelta(minutes=30)


def all_limits(value):
    return GreekExposureLimits(
        **{field: value for field in FIELDS}
    )


def position_checks(report):
    return tuple(
        check
        for check in report.checks
        if check.position_id is not None
    )


def report_for(
    portfolio,
    market_data,
    *,
    configuration=None,
    evaluated_at=NOW,
    **overrides,
):
    limits = permissive_limits(
        default_position_greek_limits=configuration,
        **overrides,
    )

    return build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=limits,
        evaluated_at=evaluated_at,
    )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
@pytest.mark.parametrize("dte", range(8))
def test_position_strategy_dte_matrix(strategy, dte):
    portfolio, market_data = make_portfolio(strategy)

    timestamp = CUTOFF - timedelta(
        days=dte,
        minutes=30,
    )

    report = report_for(
        portfolio,
        market_data,
        configuration=all_limits(0.0),
        evaluated_at=timestamp,
    )

    checks = position_checks(report)

    assert len(checks) == 10
    assert len({check.identity for check in checks}) == 10

    position = portfolio.positions[0]
    exposure = report.greek_breakdown.position_greeks[0]

    expected = {}

    for metric in METRICS:
        expected[f"Absolute {metric}"] = abs(
            getattr(exposure.greeks, metric)
        )

        expected[f"Gross {metric}"] = getattr(
            exposure.gross_greeks,
            metric,
        )

    for check in checks:
        assert check.scope == "position"
        assert check.position_id == position.position_id
        assert check.underlying_symbol == position.underlying_symbol

        assert check.observed == pytest.approx(
            expected[check.metric]
        )

        assert check.limit == 0.0

        assert check.status == (
            "BREACH"
            if expected[check.metric] > 0
            else "PASS"
        )

    assert report.overall_status == "BREACH"


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize(
    "ratio,expected_status",
    (
        (0.50, "PASS"),
        (0.80, "WARNING"),
        (1.00, "WARNING"),
        (1.25, "BREACH"),
    ),
)
def test_position_threshold_boundaries(
    field,
    ratio,
    expected_status,
):
    portfolio, market_data = make_portfolio()

    metric = field.rsplit("_", 1)[1]

    gross = field.startswith("max_gross_")

    baseline = report_for(
        portfolio,
        market_data,
    )

    exposure = baseline.greek_breakdown.position_greeks[0]

    values = (
        exposure.gross_greeks
        if gross
        else exposure.greeks
    )

    observed = abs(getattr(values, metric))

    assert observed > 0

    threshold = observed / ratio

    report = report_for(
        portfolio,
        market_data,
        configuration=GreekExposureLimits(
            **{field: threshold}
        ),
        warning_threshold_pct=80.0,
    )

    checks = position_checks(report)

    assert len(checks) == 1
    assert checks[0].observed == pytest.approx(observed)
    assert checks[0].status == expected_status


def test_position_limits_disabled_by_default():
    portfolio, market_data = make_portfolio()

    report = report_for(
        portfolio,
        market_data,
    )

    assert position_checks(report) == ()


def test_explicit_configuration_replaces_default():
    portfolio, market_data = make_portfolio()

    position_id = portfolio.positions[0].position_id

    report = report_for(
        portfolio,
        market_data,
        configuration=all_limits(0.0),
        position_greek_limits=(
            PositionGreekLimitConfig(
                position_id,
                GreekExposureLimits(max_gross_gamma=0.0),
            ),
        ),
    )

    checks = position_checks(report)

    assert len(checks) == 1
    assert checks[0].metric == "Gross gamma"
    assert checks[0].status == "BREACH"


def test_explicit_empty_configuration_disables_default():
    portfolio, market_data = make_portfolio()

    report = report_for(
        portfolio,
        market_data,
        configuration=all_limits(0.0),
        position_greek_limits=(
            PositionGreekLimitConfig(
                portfolio.positions[0].position_id,
                GreekExposureLimits(),
            ),
        ),
    )

    assert position_checks(report) == ()


def test_absent_position_configuration_ignored():
    portfolio, market_data = make_portfolio()

    report = report_for(
        portfolio,
        market_data,
        position_greek_limits=(
            PositionGreekLimitConfig(
                "ABSENT-POSITION",
                all_limits(0.0),
            ),
        ),
    )

    assert position_checks(report) == ()


def test_empty_portfolio():
    report = report_for(
        Portfolio(),
        {},
        configuration=all_limits(0.0),
    )

    assert position_checks(report) == ()
    assert report.overall_status == "PASS"


def test_exact_position_identity():
    portfolio, market_data = make_portfolio()

    original = portfolio.positions[0]

    positions = tuple(
        replace(original, position_id=position_id)
        for position_id in (
            "P001",
            "p001",
            " P001 ",
        )
    )

    portfolio = Portfolio(positions=positions)

    report = report_for(
        portfolio,
        market_data,
        position_greek_limits=(
            PositionGreekLimitConfig(
                "P001",
                all_limits(0.0),
            ),
        ),
    )

    checks = position_checks(report)

    assert len(checks) == 10

    assert {
        check.position_id for check in checks
    } == {"P001"}


def test_independent_positions():
    portfolio, market_data = make_portfolio()

    original = portfolio.positions[0]

    portfolio = Portfolio(
        positions=(
            replace(original, position_id="P002"),
            replace(original, position_id="P001"),
        ),
    )

    report = report_for(
        portfolio,
        market_data,
        configuration=all_limits(0.0),
    )

    checks = position_checks(report)

    assert len(checks) == 20
    assert len({check.identity for check in checks}) == 20

    assert [
        check.position_id for check in checks
    ] == ["P001"] * 10 + ["P002"] * 10


def test_missing_position_exposure_fails_closed(monkeypatch):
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

    report = report_for(
        portfolio,
        market_data,
        configuration=all_limits(1000000.0),
    )

    checks = position_checks(report)

    assert len(checks) == 10

    assert all(
        check.status == "BREACH"
        and check.observed is None
        for check in checks
    )

    assert report.overall_status == "BREACH"


@pytest.mark.parametrize("metric", METRICS)
@pytest.mark.parametrize(
    "invalid",
    (
        float("nan"),
        float("inf"),
        float("-inf"),
        -1.0,
        True,
        "invalid",
        10 ** 400,
    ),
)
def test_invalid_gross_exposure_fails_closed(
    monkeypatch,
    metric,
    invalid,
):
    portfolio, market_data = make_portfolio()

    original = module.calculate_portfolio_greek_breakdown

    def corrupted(*args, **kwargs):
        result = original(*args, **kwargs)

        exposure = result.position_greeks[0]

        exposure = replace(
            exposure,
            gross_greeks=replace(
                exposure.gross_greeks,
                **{metric: invalid},
            ),
        )

        return replace(
            result,
            position_greeks=(exposure,),
        )

    monkeypatch.setattr(
        module,
        "calculate_portfolio_greek_breakdown",
        corrupted,
    )

    report = report_for(
        portfolio,
        market_data,
        configuration=GreekExposureLimits(
            **{f"max_gross_{metric}": 1000000.0}
        ),
    )

    check, = position_checks(report)

    assert check.status == "BREACH"
    assert check.observed is None


@pytest.mark.parametrize("metric", METRICS)
@pytest.mark.parametrize(
    "invalid",
    (
        float("nan"),
        float("inf"),
        float("-inf"),
        True,
        "invalid",
        10 ** 400,
    ),
)
def test_invalid_net_exposure_fails_closed(
    monkeypatch,
    metric,
    invalid,
):
    portfolio, market_data = make_portfolio()

    original = module.calculate_portfolio_greek_breakdown

    def corrupted(*args, **kwargs):
        result = original(*args, **kwargs)

        exposure = result.position_greeks[0]

        exposure = replace(
            exposure,
            greeks=replace(
                exposure.greeks,
                **{metric: invalid},
            ),
        )

        return replace(
            result,
            position_greeks=(exposure,),
        )

    monkeypatch.setattr(
        module,
        "calculate_portfolio_greek_breakdown",
        corrupted,
    )

    report = report_for(
        portfolio,
        market_data,
        configuration=GreekExposureLimits(
            **{f"max_abs_{metric}": 1000000.0}
        ),
    )

    check, = position_checks(report)

    assert check.status == "BREACH"
    assert check.observed is None


@pytest.mark.parametrize(
    "attribute,prefix",
    (
        ("greeks", "Absolute"),
        ("gross_greeks", "Gross"),
    ),
)
def test_missing_greek_group_fails_closed(
    monkeypatch,
    attribute,
    prefix,
):
    portfolio, market_data = make_portfolio()

    original = module.calculate_portfolio_greek_breakdown

    def corrupted(*args, **kwargs):
        result = original(*args, **kwargs)

        exposure = replace(
            result.position_greeks[0],
            **{attribute: None},
        )

        return replace(
            result,
            position_greeks=(exposure,),
        )

    monkeypatch.setattr(
        module,
        "calculate_portfolio_greek_breakdown",
        corrupted,
    )

    report = report_for(
        portfolio,
        market_data,
        configuration=all_limits(1000000.0),
    )

    checks = tuple(
        check
        for check in position_checks(report)
        if check.metric.startswith(prefix)
    )

    assert len(checks) == 5

    assert all(
        check.status == "BREACH"
        and check.observed is None
        for check in checks
    )


def test_duplicate_position_exposure_rejected(monkeypatch):
    portfolio, market_data = make_portfolio()

    original = module.calculate_portfolio_greek_breakdown

    def corrupted(*args, **kwargs):
        result = original(*args, **kwargs)

        return replace(
            result,
            position_greeks=result.position_greeks * 2,
        )

    monkeypatch.setattr(
        module,
        "calculate_portfolio_greek_breakdown",
        corrupted,
    )

    with pytest.raises(
        ValueError,
        match="Duplicate position Greek exposure",
    ):
        report_for(
            portfolio,
            market_data,
            configuration=all_limits(0.0),
        )


def test_underlying_identity_mismatch_rejected(monkeypatch):
    portfolio, market_data = make_portfolio()

    original = module.calculate_portfolio_greek_breakdown

    def corrupted(*args, **kwargs):
        result = original(*args, **kwargs)

        exposure = replace(
            result.position_greeks[0],
            underlying_symbol="QQQ",
        )

        return replace(
            result,
            position_greeks=(exposure,),
        )

    monkeypatch.setattr(
        module,
        "calculate_portfolio_greek_breakdown",
        corrupted,
    )

    with pytest.raises(
        ValueError,
        match="underlying mismatch",
    ):
        report_for(
            portfolio,
            market_data,
            configuration=all_limits(0.0),
        )


@pytest.mark.parametrize("strategy", tuple(STRATEGIES))
def test_no_additional_pricing_calls(strategy):
    portfolio, market_data = make_portfolio(strategy)

    with patch.object(
        portfolio_module,
        "black_scholes",
        wraps=portfolio_module.black_scholes,
    ) as pricing:
        report = report_for(
            portfolio,
            market_data,
            configuration=all_limits(0.0),
        )

    assert pricing.call_count == portfolio.leg_count
    assert len(position_checks(report)) == 10


@pytest.mark.parametrize("days", (14, 30, 60, 365))
def test_longer_duration_compatibility(days):
    portfolio, market_data = make_portfolio()

    report = report_for(
        portfolio,
        market_data,
        configuration=all_limits(0.0),
        evaluated_at=CUTOFF - timedelta(days=days),
    )

    assert len(position_checks(report)) == 10


def test_legacy_valuation_compatibility():
    portfolio, market_data = make_portfolio()

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=permissive_limits(
            default_position_greek_limits=all_limits(0.0),
        ),
        valuation_date=(
            portfolio.positions[0].legs[0].expiration
            - timedelta(days=1)
        ),
    )

    assert report.evaluated_at is None
    assert len(position_checks(report)) == 10
