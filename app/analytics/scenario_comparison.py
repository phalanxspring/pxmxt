
from dataclasses import dataclass
from datetime import date, datetime
from math import isclose, isfinite

from app.analytics.exceptions import (
    FinancialMarketDataError,
    FinancialNumericalError,
)
from app.analytics.portfolio import Portfolio
from app.analytics.stress import (
    StressScenario,
    MultiUnderlyingStressScenario,
    PortfolioStressResult,
    MultiUnderlyingStressResult,
    stress_test_portfolio,
    stress_test_portfolio_multi,
    _resolve_valuation_inputs,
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

    @property
    def evaluated_at(self) -> datetime | None:
        """Evaluation timestamp inherited from the stress result."""
        return self.stress_result.evaluated_at

    @property
    def stressed_at(self) -> datetime | None:
        """Hypothetical scenario valuation timestamp."""
        return self.stress_result.stressed_at

    @property
    def expiration_crossing_count(self) -> int | None:
        """Number of option legs crossing model expiration."""
        return self.stress_result.expiration_crossing_count


@dataclass(frozen=True)
class ScenarioComparisonResult:
    """Ranked comparison of multiple portfolio stress scenarios."""

    scenario_count: int
    position_count: int
    current_value: float
    comparisons: tuple[ScenarioComparisonEntry, ...]
    worst_scenario: ScenarioComparisonEntry | None
    best_scenario: ScenarioComparisonEntry | None
    evaluated_at: datetime | None = None
    valuation_date: date | None = None

    @property
    def scenarios_with_expiration_crossings(self) -> int | None:
        """Count scenarios containing at least one crossing leg."""

        if self.evaluated_at is None:
            return None

        counts = tuple(
            entry.expiration_crossing_count
            for entry in self.comparisons
        )

        if any(count is None for count in counts):
            return None

        return sum(
            count > 0
            for count in counts
            if count is not None
        )

    @property
    def max_expiration_crossing_count(self) -> int | None:
        """Largest crossing-leg count in any individual scenario."""

        if self.evaluated_at is None:
            return None

        counts = tuple(
            entry.expiration_crossing_count
            for entry in self.comparisons
        )

        if any(count is None for count in counts):
            return None

        return max(
            (count for count in counts if count is not None),
            default=0,
        )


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
    evaluated_at: datetime | None = None,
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
        raise FinancialMarketDataError(
            "Market data must be a dictionary."
        )

    if (
        not isinstance(scenarios, tuple)
        or not scenarios
    ):
        raise ValueError(
            "Scenarios must be a nonempty tuple."
        )

    valuation_date, evaluated_at = _resolve_valuation_inputs(
        valuation_date,
        evaluated_at,
    )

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
                evaluated_at=evaluated_at,
            )

        else:
            result = stress_test_portfolio_multi(
                portfolio,
                market_data=market_data,
                scenario=scenario,
                valuation_date=valuation_date,
                evaluated_at=evaluated_at,
            )

        if result.evaluated_at != evaluated_at:
            raise ValueError(
                "Stress scenario produced an inconsistent "
                "evaluation timestamp."
            )

        if evaluated_at is not None:
            if result.stressed_at is None:
                raise ValueError(
                    "Stress scenario omitted its stressed timestamp."
                )

            if result.stressed_at < evaluated_at:
                raise ValueError(
                    "Stress scenario produced a stressed timestamp "
                    "before its evaluation timestamp."
                )

        if not all(
            isfinite(value)
            for value in (
                result.current_value,
                result.stressed_value,
                result.pnl_change,
            )
        ):
            raise FinancialNumericalError(
                "Nonfinite stress scenario comparison values."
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
            try:
                pnl_percentage = (
                    result.pnl_change / denominator
                ) * 100.0

                if not isfinite(pnl_percentage):
                    raise FinancialNumericalError(
                        "Nonfinite scenario comparison percentage."
                    )

            except (
                OverflowError,
                FloatingPointError,
                ZeroDivisionError,
            ) as exc:
                raise FinancialNumericalError(
                    "Scenario comparison percentage overflow."
                ) from exc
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
        evaluated_at=evaluated_at,
        valuation_date=valuation_date,
    )
