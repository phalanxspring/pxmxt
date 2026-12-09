"""Contract-aware fractional portfolio risk report regression."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.analytics import portfolio_risk_report as module
from app.analytics.portfolio import (
    Portfolio,
    calculate_portfolio_greeks,
)
from app.analytics.portfolio_risk_report import (
    RiskLimitConfig,
    build_portfolio_risk_report,
)
from app.analytics.risk import assess_portfolio_risk
from app.analytics.scenario_comparison import (
    compare_stress_scenarios,
)
from app.analytics.stress import StressScenario
from app.data.product_policy import ProductPolicyError
from app.market_calendar import MarketCalendarError
from app.market_time import exchange_date

from tests.test_scenario_provenance import (
    CUTOFF,
    EXPIRATION,
    STRATEGIES,
    make_portfolio as make_scenario_portfolio,
    make_scenario,
)


UTC = timezone.utc

METRICS = (
    "delta",
    "gamma",
    "theta",
    "vega",
    "rho",
)


def make_portfolio(
    strategy="long_call",
    *,
    expiration=EXPIRATION,
):
    """Build a portfolio with valid synthetic entry economics."""

    portfolio, market_data = make_scenario_portfolio(
        strategy,
        expiration=expiration,
    )

    if strategy in ("bull_put", "bear_call"):
        premiums = {
            "long": 1.0,
            "short": 2.0,
        }

    elif strategy in ("bull_call", "bear_put"):
        premiums = {
            "long": 2.0,
            "short": 1.0,
        }

    else:
        return portfolio, market_data

    positions = tuple(
        replace(
            position,
            legs=tuple(
                replace(
                    leg,
                    entry_price=premiums[leg.side],
                )
                for leg in position.legs
            ),
        )
        for position in portfolio.positions
    )

    return (
        replace(portfolio, positions=positions),
        market_data,
    )


@pytest.mark.parametrize(
    "strategy,expected_loss,expected_buying_power",
    [
        ("long_call", 200.0, 200.0),
        ("short_call", None, None),
        ("long_put", 200.0, 200.0),
        ("short_put", 19800.0, 20000.0),
        ("bull_put", 800.0, 800.0),
        ("bear_call", 800.0, 800.0),
        ("bull_call", 200.0, 200.0),
        ("bear_put", 200.0, 200.0),
    ],
)
def test_fractional_risk_fixture_economics(
    strategy,
    expected_loss,
    expected_buying_power,
):
    """Verify entry economics independently of fractional pricing."""

    portfolio, _ = make_portfolio(strategy)

    risk = assess_portfolio_risk(portfolio)

    assert risk.position_count == 1
    assert risk.total_max_loss == expected_loss
    assert risk.total_capital_at_risk == expected_loss

    assert (
        risk.total_buying_power_requirement
        == expected_buying_power
    )

    position_risk = risk.position_risks[0]

    assert position_risk.max_loss == expected_loss
    assert position_risk.capital_at_risk == expected_loss

    assert (
        position_risk.buying_power_requirement
        == expected_buying_power
    )

    if strategy == "short_call":
        assert position_risk.risk_status == "unlimited"
        assert risk.unlimited_risk_positions == 1
        assert risk.defined_risk_positions == 0
    else:
        assert position_risk.risk_status == "defined"
        assert risk.unlimited_risk_positions == 0
        assert risk.defined_risk_positions == 1


def permissive_limits(**overrides):
    values = {
        "max_underlying_risk_pct": 100.0,
        "max_position_risk_pct": 100.0,
        "warning_threshold_pct": 100.0,
    }

    values.update(overrides)

    return RiskLimitConfig(**values)


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("dte", range(8))
@pytest.mark.parametrize("interface", ["single", "multi"])
def test_fractional_risk_report_matrix(
    strategy,
    dte,
    interface,
):
    portfolio, market_data = make_portfolio(strategy)

    now = CUTOFF - timedelta(
        days=dte,
        minutes=30,
    )

    remaining = (CUTOFF - now).total_seconds()

    scenarios = (
        make_scenario("before", interface, remaining - 1),
        make_scenario("at", interface, remaining),
        make_scenario("after", interface, remaining + 1),
    )

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=permissive_limits(),
        stress_scenarios=scenarios,
        evaluated_at=now,
    )

    expected_greeks = calculate_portfolio_greeks(
        portfolio,
        market_data=market_data,
        evaluated_at=now,
    )

    expected_stress = compare_stress_scenarios(
        portfolio,
        market_data=market_data,
        scenarios=scenarios,
        evaluated_at=now,
    )

    assert report.evaluated_at == now
    assert report.evaluated_at.tzinfo == UTC

    assert report.valuation_date == (
        EXPIRATION - timedelta(days=dte)
    )

    assert report.portfolio_greeks == expected_greeks

    assert report.portfolio_risk == (
        assess_portfolio_risk(portfolio)
    )

    assert report.scenario_comparison == expected_stress

    assert report.scenario_comparison.evaluated_at == now

    assert report.scenario_comparison.valuation_date is None

    assert report.scenarios_with_expiration_crossings == 2

    assert report.max_expiration_crossing_count == (
        len(STRATEGIES[strategy])
    )

    assert report.portfolio_risk.position_count == 1

    assert len(report.portfolio_exposure) == 1

    for metric in METRICS:
        assert getattr(
            report.portfolio_greeks,
            metric,
        ) == pytest.approx(
            getattr(expected_greeks, metric)
        )

    unlimited = next(
        check for check in report.checks
        if check.metric == (
            "Unlimited or unquantified position risk"
        )
    )

    if strategy == "short_call":
        assert unlimited.status == "BREACH"
        assert report.overall_status == "BREACH"
        assert report.portfolio_risk.total_max_loss is None
    else:
        assert unlimited.status == "PASS"
        assert report.portfolio_risk.total_max_loss is not None


@pytest.mark.parametrize(
    "zone",
    ["UTC", "Pacific/Honolulu", "America/New_York"],
)
def test_risk_report_timezone_equivalence(zone):
    portfolio, market_data = make_portfolio()

    now = CUTOFF - timedelta(minutes=30)

    kwargs = {
        "market_data": market_data,
        "stress_scenarios": (
            make_scenario("crossing", "single", 1800),
        ),
    }

    expected = build_portfolio_risk_report(
        portfolio,
        evaluated_at=now,
        **kwargs,
    )

    actual = build_portfolio_risk_report(
        portfolio,
        evaluated_at=now.astimezone(ZoneInfo(zone)),
        **kwargs,
    )

    assert actual == expected
    assert actual.evaluated_at.tzinfo == UTC


@pytest.mark.parametrize(
    "stamp, expected",
    [
        (
            "2026-12-08T04:59:59+00:00",
            date(2026, 12, 7),
        ),
        (
            "2026-12-08T05:00:00+00:00",
            date(2026, 12, 8),
        ),
        (
            "2026-07-08T03:59:59+00:00",
            date(2026, 7, 7),
        ),
        (
            "2026-07-08T04:00:00+00:00",
            date(2026, 7, 8),
        ),
    ],
)
def test_exchange_local_reporting_date(stamp, expected):
    now = datetime.fromisoformat(stamp)

    report = build_portfolio_risk_report(
        Portfolio(),
        market_data={},
        evaluated_at=now,
    )

    assert report.valuation_date == expected
    assert report.evaluated_at == now


@pytest.mark.parametrize("strategy", STRATEGIES)
@pytest.mark.parametrize("seconds", [0, 1, 3600])
def test_expired_current_position_rejected(
    strategy,
    seconds,
):
    portfolio, market_data = make_portfolio(strategy)

    with pytest.raises(
        ValueError,
        match="model expiration",
    ):
        build_portfolio_risk_report(
            portfolio,
            market_data=market_data,
            evaluated_at=(
                CUTOFF + timedelta(seconds=seconds)
            ),
        )


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_microsecond_before_expiration(strategy):
    portfolio, market_data = make_portfolio(strategy)

    now = CUTOFF - timedelta(microseconds=1)

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        stress_scenarios=(
            make_scenario("crossing", "single", 0.000001),
        ),
        evaluated_at=now,
    )

    assert report.evaluated_at == now

    assert report.max_expiration_crossing_count == (
        len(STRATEGIES[strategy])
    )


@pytest.mark.parametrize("interface", ["single", "multi"])
def test_early_close_risk_report(interface):
    expiration = date(2026, 11, 27)

    cutoff = datetime(
        2026, 11, 27, 18,
        tzinfo=UTC,
    )

    now = cutoff - timedelta(minutes=30)

    portfolio, market_data = make_portfolio(
        expiration=expiration,
    )

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        stress_scenarios=(
            make_scenario("before", interface, 1799),
            make_scenario("at", interface, 1800),
        ),
        evaluated_at=now,
    )

    entries = {
        entry.scenario_name: entry
        for entry in report.scenario_comparison.comparisons
    }

    assert entries["before"].expiration_crossing_count == 0
    assert entries["at"].expiration_crossing_count == 1
    assert entries["at"].stressed_at == cutoff

    assert report.valuation_date == expiration
    assert report.scenarios_with_expiration_crossings == 1


@pytest.mark.parametrize("days", [14, 30, 60, 365])
def test_longer_duration_risk_reports(days):
    portfolio, market_data = make_portfolio()

    now = CUTOFF - timedelta(days=days, hours=1)

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        evaluated_at=now,
    )

    assert report.valuation_date == exchange_date(now)

    assert report.portfolio_greeks == (
        calculate_portfolio_greeks(
            portfolio,
            market_data=market_data,
            evaluated_at=now,
        )
    )


def test_missing_contract_metadata_rejected():
    portfolio, market_data = make_portfolio()

    position = portfolio.positions[0]

    leg = replace(position.legs[0], contract=None)

    portfolio = Portfolio(
        positions=(
            replace(position, legs=(leg,)),
        ),
    )

    with pytest.raises(
        ValueError,
        match="contract metadata",
    ):
        build_portfolio_risk_report(
            portfolio,
            market_data=market_data,
            evaluated_at=CUTOFF - timedelta(hours=1),
        )


def test_unsupported_contract_rejected():
    portfolio, market_data = make_portfolio()

    position = portfolio.positions[0]
    original = position.legs[0]

    contract = original.contract.model_copy(
        update={"multiplier": 10},
    )

    leg = replace(
        original,
        multiplier=10,
        contract=contract,
    )

    portfolio = Portfolio(
        positions=(
            replace(position, legs=(leg,)),
        ),
    )

    with pytest.raises(ProductPolicyError):
        build_portfolio_risk_report(
            portfolio,
            market_data=market_data,
            evaluated_at=CUTOFF - timedelta(hours=1),
        )


def test_calendar_failure_propagates(monkeypatch):
    portfolio, market_data = make_portfolio()

    def unavailable(*args, **kwargs):
        raise MarketCalendarError("calendar unavailable")

    monkeypatch.setattr(
        "app.expiration_time.get_market_session",
        unavailable,
    )

    with pytest.raises(MarketCalendarError):
        build_portfolio_risk_report(
            portfolio,
            market_data=market_data,
            evaluated_at=CUTOFF - timedelta(hours=1),
        )


@pytest.mark.parametrize(
    "invalid",
    [
        datetime(2026, 12, 11, 15),
        date(2026, 12, 11),
        "2026-12-11T15:00:00Z",
        12345,
        True,
    ],
)
def test_invalid_evaluation_timestamp(invalid):
    with pytest.raises(ValueError, match="timezone"):
        build_portfolio_risk_report(
            Portfolio(),
            market_data={},
            evaluated_at=invalid,
        )


def test_conflicting_valuation_inputs():
    with pytest.raises(
        ValueError,
        match="mutually exclusive",
    ):
        build_portfolio_risk_report(
            Portfolio(),
            market_data={},
            valuation_date=EXPIRATION,
            evaluated_at=CUTOFF,
        )


def test_legacy_risk_report_provenance():
    portfolio, market_data = make_portfolio()

    day = EXPIRATION - timedelta(days=1)

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        valuation_date=day,
        stress_scenarios=(
            StressScenario("legacy", 0.0, 0.0),
        ),
    )

    assert report.valuation_date == day
    assert report.evaluated_at is None

    assert report.scenario_comparison.valuation_date == day
    assert report.scenario_comparison.evaluated_at is None

    assert report.scenarios_with_expiration_crossings is None
    assert report.max_expiration_crossing_count is None


def test_no_scenarios_preserves_unknown_diagnostics():
    portfolio, market_data = make_portfolio()

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        evaluated_at=CUTOFF - timedelta(minutes=30),
    )

    assert report.scenario_comparison is None
    assert report.scenarios_with_expiration_crossings is None
    assert report.max_expiration_crossing_count is None


@pytest.mark.parametrize("interface", ["single", "multi"])
def test_known_zero_crossings(interface):
    portfolio, market_data = make_portfolio()

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        stress_scenarios=(
            make_scenario("before", interface, 60),
        ),
        evaluated_at=CUTOFF - timedelta(minutes=30),
    )

    assert report.scenarios_with_expiration_crossings == 0
    assert report.max_expiration_crossing_count == 0


@pytest.mark.parametrize("interface", ["single", "multi"])
def test_empty_fractional_risk_report(interface):
    report = build_portfolio_risk_report(
        Portfolio(),
        market_data={},
        stress_scenarios=(
            make_scenario("empty", interface, 1800),
        ),
        evaluated_at=CUTOFF,
    )

    assert report.overall_status == "PASS"
    assert report.portfolio_risk.position_count == 0
    assert report.portfolio_exposure == ()

    for metric in METRICS:
        assert getattr(report.portfolio_greeks, metric) == 0

    assert report.scenarios_with_expiration_crossings == 0
    assert report.max_expiration_crossing_count == 0


@pytest.mark.parametrize(
    "metric, limit_name, check_name",
    [
        ("delta", "max_abs_delta", "Absolute delta"),
        ("gamma", "max_abs_gamma", "Absolute gamma"),
        ("vega", "max_abs_vega", "Absolute vega"),
        ("rho", "max_abs_rho", "Absolute rho"),
    ],
)
def test_fractional_greek_limit_enforcement(
    metric,
    limit_name,
    check_name,
):
    portfolio, market_data = make_portfolio()

    now = CUTOFF - timedelta(minutes=30)

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=permissive_limits(**{limit_name: 0.0}),
        evaluated_at=now,
    )

    check = next(
        check for check in report.checks
        if check.metric == check_name
    )

    assert check.observed == pytest.approx(
        abs(getattr(report.portfolio_greeks, metric))
    )

    assert check.observed > 0
    assert check.status == "BREACH"
    assert report.overall_status == "BREACH"


def test_fractional_stress_loss_limit():
    portfolio, market_data = make_portfolio()

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        limits=permissive_limits(max_stress_loss=0.0),
        stress_scenarios=(
            StressScenario(
                "decline",
                -10.0,
                0.0,
                seconds_forward=1800,
            ),
        ),
        evaluated_at=CUTOFF - timedelta(minutes=30),
    )

    check = next(
        check for check in report.checks
        if check.metric == "Stress loss: decline"
    )

    entry = report.scenario_comparison.comparisons[0]

    assert check.observed == pytest.approx(
        max(0.0, -entry.pnl_change)
    )

    assert check.observed > 0
    assert check.status == "BREACH"
    assert report.overall_status == "BREACH"


@pytest.mark.parametrize(
    "defect, message",
    [
        ("timestamp", "inconsistent evaluation timestamp"),
        ("date", "inconsistent valuation date"),
    ],
)
def test_inconsistent_scenario_provenance(
    monkeypatch,
    defect,
    message,
):
    portfolio, market_data = make_portfolio()

    now = CUTOFF - timedelta(minutes=30)

    original = module.compare_stress_scenarios

    def corrupted(*args, **kwargs):
        result = original(*args, **kwargs)

        if defect == "timestamp":
            return replace(
                result,
                evaluated_at=now - timedelta(seconds=1),
            )

        return replace(
            result,
            valuation_date=EXPIRATION,
        )

    monkeypatch.setattr(
        module,
        "compare_stress_scenarios",
        corrupted,
    )

    with pytest.raises(ValueError, match=message):
        build_portfolio_risk_report(
            portfolio,
            market_data=market_data,
            stress_scenarios=(
                make_scenario("invalid", "single", 60),
            ),
            evaluated_at=now,
        )


def test_shared_timestamp_forwarded(monkeypatch):
    portfolio, market_data = make_portfolio()

    now = CUTOFF - timedelta(minutes=30)

    calls = []

    original_greeks = module.calculate_portfolio_greek_breakdown
    original_stress = module.compare_stress_scenarios

    def capture_greeks(*args, **kwargs):
        calls.append(
            (
                "greeks",
                kwargs["evaluated_at"],
                kwargs["valuation_date"],
            )
        )

        return original_greeks(*args, **kwargs)

    def capture_stress(*args, **kwargs):
        calls.append(
            (
                "stress",
                kwargs["evaluated_at"],
                kwargs["valuation_date"],
            )
        )

        return original_stress(*args, **kwargs)

    monkeypatch.setattr(
        module,
        "calculate_portfolio_greek_breakdown",
        capture_greeks,
    )

    monkeypatch.setattr(
        module,
        "compare_stress_scenarios",
        capture_stress,
    )

    report = build_portfolio_risk_report(
        portfolio,
        market_data=market_data,
        stress_scenarios=(
            make_scenario("test", "single", 60),
        ),
        evaluated_at=now.astimezone(
            ZoneInfo("Pacific/Honolulu")
        ),
    )

    assert calls == [
        ("greeks", now, None),
        ("stress", now, None),
    ]

    assert report.evaluated_at == now
