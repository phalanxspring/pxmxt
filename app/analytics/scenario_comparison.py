
from dataclasses import dataclass
from datetime import date
from math import isclose

from app.analytics.portfolio import Portfolio
from app.analytics.stress import (
    StressScenario,
    MultiUnderlyingStressScenario,
    PortfolioStressResult,
    MultiUnderlyingStressResult,
    stress_test_portfolio,
    stress_test_portfolio_multi,
)


# ============================================================
# Result models
# ============================================================

@dataclass(frozen=True)
class ScenarioComparisonEntry:
    """Comparison metrics for one stress scenario."""

    rank: int
    scenario_name: str
    position_count: int
    current_value: float
    stressed_value: float
    pnl_change: float
    pnl_pct_of_current_value: float | None
    stress_result: (
        PortfolioStressResult | MultiUnderlyingStressResult
    )


@dataclass(frozen=True)
class ScenarioComparisonResult:
    """Ranked comparison of multiple portfolio stress scenarios."""

    scenario_count: int
    position_count: int
    current_value: float
    comparisons: tuple[ScenarioComparisonEntry, ...]
    worst_scenario: ScenarioComparisonEntry | None
    best_scenario: ScenarioComparisonEntry | None


# ============================================================
# Scenario comparison engine
# ============================================================

def compare_stress_scenarios(
    portfolio: Portfolio,
    *,
    market_data: dict,
    scenarios: tuple[
        StressScenario | MultiUnderlyingStressScenario, ...
    ],
    valuation_date: date | None = None,
) -> ScenarioComparisonResult:
    """
    Run and rank multiple stress scenarios against one portfolio.

    Scenarios are ranked from worst to best by P/L change.

    Negative P/L represents a loss.
    Positive P/L represents a gain.

    pnl_pct_of_current_value uses the absolute net current
    portfolio market value as its denominator.

    It is None when current portfolio value is zero or when
    the denominator is too small to provide a meaningful ratio.

    This percentage is a comparison metric, not a measure of
    maximum loss, buying power, or capital at risk.

    Supports:
        - StressScenario
        - MultiUnderlyingStressScenario

    All scenarios must produce the same current portfolio value.
    """

    if not isinstance(portfolio, Portfolio):
        raise ValueError("A valid Portfolio object is required.")

    if not isinstance(market_data, dict):
        raise ValueError("Market data must be a dictionary.")

    if (
        not isinstance(scenarios, tuple)
        or not scenarios
    ):
        raise ValueError(
            "Scenarios must be a nonempty tuple."
        )

    if valuation_date is not None and not isinstance(
        valuation_date, date
    ):
        raise ValueError("Valuation date must be a date.")

    if not all(
        isinstance(
            scenario,
            (StressScenario, MultiUnderlyingStressScenario),
        )
        for scenario in scenarios
    ):
        raise ValueError(
            "Every scenario must be a supported stress scenario."
        )

    scenario_names = [
        scenario.name
        for scenario in scenarios
    ]

    if len(scenario_names) != len(set(scenario_names)):
        raise ValueError(
            "Scenario names must be unique."
        )

    raw_results = []

    # --------------------------------------------------------
    # Run each scenario
    # --------------------------------------------------------

    for scenario in scenarios:

        if isinstance(scenario, StressScenario):
            result = stress_test_portfolio(
                portfolio,
                market_data=market_data,
                scenario=scenario,
                valuation_date=valuation_date,
            )

        else:
            result = stress_test_portfolio_multi(
                portfolio,
                market_data=market_data,
                scenario=scenario,
                valuation_date=valuation_date,
            )

        raw_results.append(result)

    # --------------------------------------------------------
    # Verify consistent current portfolio valuation
    # --------------------------------------------------------

    current_value = raw_results[0].current_value

    for result in raw_results[1:]:
        if not isclose(
            result.current_value,
            current_value,
            rel_tol=1e-9,
            abs_tol=1e-8,
        ):
            raise ValueError(
                "Stress scenarios produced inconsistent "
                "current portfolio values."
            )

    # --------------------------------------------------------
    # Calculate comparison metrics
    # --------------------------------------------------------

    denominator = abs(current_value)

    entries = []

    for result in raw_results:

        if denominator > 1e-8:
            pnl_percentage = (
                result.pnl_change / denominator
            ) * 100.0
        else:
            pnl_percentage = None

        entries.append(
            ScenarioComparisonEntry(
                rank=0,
                scenario_name=result.scenario_name,
                position_count=result.position_count,
                current_value=result.current_value,
                stressed_value=result.stressed_value,
                pnl_change=result.pnl_change,
                pnl_pct_of_current_value=pnl_percentage,
                stress_result=result,
            )
        )

    # --------------------------------------------------------
    # Rank worst to best
    # --------------------------------------------------------

    ranked_entries = sorted(
        entries,
        key=lambda entry: (
            entry.pnl_change,
            entry.scenario_name,
        ),
    )

    ranked_entries = tuple(
        ScenarioComparisonEntry(
            rank=index,
            scenario_name=entry.scenario_name,
            position_count=entry.position_count,
            current_value=entry.current_value,
            stressed_value=entry.stressed_value,
            pnl_change=entry.pnl_change,
            pnl_pct_of_current_value=(
                entry.pnl_pct_of_current_value
            ),
            stress_result=entry.stress_result,
        )
        for index, entry in enumerate(
            ranked_entries,
            start=1,
        )
    )

    # --------------------------------------------------------
    # Identify worst and best scenarios
    # --------------------------------------------------------

    worst_scenario = (
        ranked_entries[0]
        if ranked_entries
        else None
    )

    best_scenario = (
        ranked_entries[-1]
        if ranked_entries
        else None
    )

    return ScenarioComparisonResult(
        scenario_count=len(ranked_entries),
        position_count=len(portfolio.positions),
        current_value=current_value,
        comparisons=ranked_entries,
        worst_scenario=worst_scenario,
        best_scenario=best_scenario,
    )
