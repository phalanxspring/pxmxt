from fractions import Fraction
from math import nextafter, inf, isfinite
from sys import float_info

import pytest

from app.analytics.portfolio_risk_report import (
    GreekExposureLimits,
    RiskLimitConfig,
    _evaluate_limit,
    _evaluate_optional_limit,
    _absolute_risk_observation,
)


FIELDS = (
    "max_abs_delta",
    "max_abs_gamma",
    "max_abs_theta",
    "max_abs_vega",
    "max_abs_rho",
    "max_gross_delta",
    "max_gross_gamma",
    "max_gross_theta",
    "max_gross_vega",
    "max_gross_rho",
)

INVALID = (
    float("nan"),
    float("inf"),
    float("-inf"),
    True,
    False,
    "100",
    None,
    [],
    {},
    10 ** 400,
    -(10 ** 400),
)

LIMITS = (
    0.0,
    nextafter(0.0, inf),
    1e-320,
    1e-300,
    1e-100,
    0.01,
    1.0,
    100.0,
    1e100,
    1e306,
    1e307,
    1e308,
    float_info.max,
)

PERCENTAGES = (
    nextafter(0.0, inf),
    1e-300,
    0.01,
    1.0,
    25.0,
    50.0,
    80.0,
    99.0,
    100.0,
)


def evaluate(observed, limit, percentage=80.0, **scope):
    return _evaluate_limit(
        metric="Absolute delta",
        observed=observed,
        limit=limit,
        unit="test units",
        warning_threshold_pct=percentage,
        **scope,
    )


def exact_status(observed, limit, percentage):
    observed = Fraction(observed)
    limit = Fraction(limit)
    percentage = Fraction(percentage)

    if observed > limit:
        return "BREACH"

    if (
        limit > 0
        and observed * 100 >= limit * percentage
    ):
        return "WARNING"

    return "PASS"


def boundary_cases():
    cases = []

    for limit in LIMITS:
        for percentage in PERCENTAGES:
            boundary = float(
                Fraction(limit)
                * Fraction(percentage)
                / 100
            )

            candidates = {
                0.0,
                boundary,
                nextafter(boundary, 0.0),
                nextafter(boundary, inf),
                limit,
                nextafter(limit, 0.0),
                nextafter(limit, inf),
            }

            for observed in sorted(candidates):
                if isfinite(observed) and observed >= 0:
                    cases.append(
                        (observed, limit, percentage)
                    )

    return cases


@pytest.mark.parametrize("value", INVALID + (-1.0,))
def test_invalid_observation(value):
    check = evaluate(value, 100.0)

    assert check.status == "BREACH"
    assert check.observed is None


@pytest.mark.parametrize("value", INVALID)
def test_invalid_absolute_observation(value):
    assert _absolute_risk_observation(value) is None


@pytest.mark.parametrize("value", (-100.0, -1, -0.0, 0, 100))
def test_valid_absolute_observation(value):
    assert _absolute_risk_observation(value) == abs(value)


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize(
    "value",
    tuple(v for v in INVALID if v is not None) + (-1,),
)
def test_invalid_configuration(field, value):
    with pytest.raises(ValueError):
        GreekExposureLimits(**{field: value})

    with pytest.raises(ValueError):
        RiskLimitConfig(**{field: value})


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("value", LIMITS)
def test_valid_configuration(field, value):
    scoped = GreekExposureLimits(**{field: value})
    portfolio = RiskLimitConfig(**{field: value})

    assert getattr(scoped, field) == value
    assert getattr(portfolio, field) == value


@pytest.mark.parametrize(
    "field",
    (
        "max_underlying_risk_pct",
        "max_position_risk_pct",
        "warning_threshold_pct",
    ),
)
@pytest.mark.parametrize(
    "value",
    INVALID + (-1.0, 101.0),
)
def test_invalid_percentage_configuration(field, value):
    with pytest.raises(ValueError):
        RiskLimitConfig(**{field: value})


@pytest.mark.parametrize("value", INVALID + (-1.0,))
def test_invalid_direct_limit(value):
    with pytest.raises(ValueError):
        evaluate(1.0, value)


@pytest.mark.parametrize(
    "value",
    INVALID + (-1.0, 0.0, 101.0),
)
def test_invalid_direct_warning_percentage(value):
    with pytest.raises(ValueError):
        evaluate(1.0, 100.0, value)


@pytest.mark.parametrize(
    "observed,limit,percentage,expected",
    (
        (0.0, 0.0, 80.0, "PASS"),
        (1.0, 0.0, 80.0, "BREACH"),
        (0.0, 100.0, 80.0, "PASS"),
        (79.0, 100.0, 80.0, "PASS"),
        (80.0, 100.0, 80.0, "WARNING"),
        (100.0, 100.0, 80.0, "WARNING"),
        (101.0, 100.0, 80.0, "BREACH"),
        (1e308, 1e308, 100.0, "WARNING"),
        (9e307, 1e308, 80.0, "WARNING"),
        (0.0, 1e-320, 1e-300, "PASS"),
    ),
)
def test_explicit_boundaries(
    observed, limit, percentage, expected
):
    assert evaluate(
        observed, limit, percentage
    ).status == expected


@pytest.mark.parametrize(
    "scope",
    (
        {},
        {"underlying_symbol": "SPY"},
        {
            "underlying_symbol": "SPY",
            "position_id": " P001 ",
        },
    ),
)
@pytest.mark.parametrize("value", INVALID + (-1.0,))
def test_invalid_observation_preserves_scope(scope, value):
    check = evaluate(value, 100.0, **scope)

    assert check.status == "BREACH"
    assert check.observed is None

    assert check.identity == (
        "Absolute delta",
        scope.get("underlying_symbol", ""),
        scope.get("position_id", ""),
    )


@pytest.mark.parametrize("value", INVALID)
def test_disabled_limit_skips_observation(value):
    checks = []

    _evaluate_optional_limit(
        checks,
        metric="Absolute delta",
        observed=value,
        limit=None,
        unit="test units",
        warning_threshold_pct=80.0,
    )

    assert checks == []


def test_missing_configured_observation():
    checks = []

    _evaluate_optional_limit(
        checks,
        metric="Gross gamma",
        observed=None,
        limit=100.0,
        unit="test units",
        warning_threshold_pct=80.0,
        underlying_symbol="SPY",
        position_id="P001",
    )

    check, = checks

    assert check.status == "BREACH"
    assert check.observed is None
    assert check.identity == (
        "Gross gamma", "SPY", "P001"
    )


def test_exact_arithmetic_boundary_audit():
    cases = boundary_cases()
    discrepancies = []

    for observed, limit, percentage in cases:
        expected = exact_status(
            observed, limit, percentage
        )

        actual = evaluate(
            observed, limit, percentage
        ).status

        if expected != actual:
            discrepancies.append(
                (
                    observed,
                    limit,
                    percentage,
                    expected,
                    actual,
                )
            )

    print()
    print(f"Exact boundary cases: {len(cases)}")
    print(f"Classification differences: {len(discrepancies)}")

    for observed, limit, pct, expected, actual in discrepancies:
        print(
            f"limit={limit:.17g}, "
            f"warning_pct={pct:.17g}, "
            f"observed={observed:.17g}, "
            f"expected={expected}, actual={actual}"
        )

    assert not discrepancies, (
        f"{len(discrepancies)} exact arithmetic "
        "classification discrepancies remain."
    )
