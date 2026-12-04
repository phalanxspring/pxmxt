
import unittest
from datetime import date, timedelta

from app.analytics.portfolio import (
    OptionLeg,
    OpenPosition,
    Portfolio,
)

from app.analytics.stress import (
    StressScenario,
    UnderlyingStress,
    MultiUnderlyingStressScenario,
)

from app.analytics.scenario_comparison import (
    compare_stress_scenarios,
    ScenarioComparisonResult,
)


class TestScenarioComparison(unittest.TestCase):

    def setUp(self):
        self.today = date(2026, 12, 3)
        self.expiration = self.today + timedelta(days=30)

        spy_call = OptionLeg(
            underlying_symbol="SPY",
            option_type="call",
            side="long",
            strike=600.0,
            expiration=self.expiration,
            quantity=1,
            multiplier=100,
            entry_price=5.0,
        )

        qqq_call = OptionLeg(
            underlying_symbol="QQQ",
            option_type="call",
            side="long",
            strike=400.0,
            expiration=self.expiration,
            quantity=1,
            multiplier=100,
            entry_price=5.0,
        )

        self.portfolio = Portfolio(
            positions=(
                OpenPosition(
                    position_id="SPY-LONG-CALL",
                    strategy="long_call",
                    legs=(spy_call,),
                ),
                OpenPosition(
                    position_id="QQQ-LONG-CALL",
                    strategy="long_call",
                    legs=(qqq_call,),
                ),
            )
        )

        self.market_data = {
            f"SPY|call|600.0|{self.expiration.isoformat()}": {
                "spot": 605.0,
                "volatility": 0.20,
                "risk_free_rate": 0.04,
                "dividend_yield": 0.01,
            },
            f"QQQ|call|400.0|{self.expiration.isoformat()}": {
                "spot": 405.0,
                "volatility": 0.25,
                "risk_free_rate": 0.04,
                "dividend_yield": 0.005,
            },
        }

        self.scenarios = (
            StressScenario(
                "bullish",
                5.0,
                0.0,
            ),
            StressScenario(
                "neutral",
                0.0,
                0.0,
            ),
            StressScenario(
                "bearish",
                -5.0,
                0.10,
            ),
        )

    def test_returns_comparison_result(self):
        result = compare_stress_scenarios(
            self.portfolio,
            market_data=self.market_data,
            scenarios=self.scenarios,
            valuation_date=self.today,
        )

        self.assertIsInstance(
            result,
            ScenarioComparisonResult,
        )

    def test_scenarios_are_ranked_worst_to_best(self):
        result = compare_stress_scenarios(
            self.portfolio,
            market_data=self.market_data,
            scenarios=self.scenarios,
            valuation_date=self.today,
        )

        pnl_values = [
            entry.pnl_change
            for entry in result.comparisons
        ]

        self.assertEqual(
            pnl_values,
            sorted(pnl_values),
        )

    def test_ranks_are_sequential(self):
        result = compare_stress_scenarios(
            self.portfolio,
            market_data=self.market_data,
            scenarios=self.scenarios,
            valuation_date=self.today,
        )

        self.assertEqual(
            [entry.rank for entry in result.comparisons],
            [1, 2, 3],
        )

    def test_worst_and_best_scenarios_are_identified(self):
        result = compare_stress_scenarios(
            self.portfolio,
            market_data=self.market_data,
            scenarios=self.scenarios,
            valuation_date=self.today,
        )

        self.assertEqual(
            result.worst_scenario,
            result.comparisons[0],
        )

        self.assertEqual(
            result.best_scenario,
            result.comparisons[-1],
        )

        self.assertLessEqual(
            result.worst_scenario.pnl_change,
            result.best_scenario.pnl_change,
        )

    def test_scenario_count_and_position_count(self):
        result = compare_stress_scenarios(
            self.portfolio,
            market_data=self.market_data,
            scenarios=self.scenarios,
            valuation_date=self.today,
        )

        self.assertEqual(result.scenario_count, 3)
        self.assertEqual(result.position_count, 2)

    def test_current_value_is_consistent(self):
        result = compare_stress_scenarios(
            self.portfolio,
            market_data=self.market_data,
            scenarios=self.scenarios,
            valuation_date=self.today,
        )

        for entry in result.comparisons:
            self.assertAlmostEqual(
                entry.current_value,
                result.current_value,
            )

    def test_percentage_impact_is_calculated(self):
        result = compare_stress_scenarios(
            self.portfolio,
            market_data=self.market_data,
            scenarios=self.scenarios,
            valuation_date=self.today,
        )

        for entry in result.comparisons:
            expected = (
                entry.pnl_change
                / abs(result.current_value)
            ) * 100.0

            self.assertAlmostEqual(
                entry.pnl_pct_of_current_value,
                expected,
            )

    def test_mixed_scenario_types_are_supported(self):
        multi_scenario = MultiUnderlyingStressScenario(
            name="mixed_market",
            underlying_stresses=(
                UnderlyingStress("SPY", 5.0, 0.0),
                UnderlyingStress("QQQ", -5.0, 0.0),
            ),
        )

        scenarios = (
            StressScenario("neutral", 0.0, 0.0),
            multi_scenario,
        )

        result = compare_stress_scenarios(
            self.portfolio,
            market_data=self.market_data,
            scenarios=scenarios,
            valuation_date=self.today,
        )

        self.assertEqual(result.scenario_count, 2)

        self.assertTrue(
            any(
                entry.scenario_name == "mixed_market"
                for entry in result.comparisons
            )
        )

    def test_duplicate_scenario_names_are_rejected(self):
        scenarios = (
            StressScenario("duplicate", 5.0, 0.0),
            StressScenario("duplicate", -5.0, 0.0),
        )

        with self.assertRaises(ValueError):
            compare_stress_scenarios(
                self.portfolio,
                market_data=self.market_data,
                scenarios=scenarios,
                valuation_date=self.today,
            )

    def test_empty_scenario_collection_is_rejected(self):
        with self.assertRaises(ValueError):
            compare_stress_scenarios(
                self.portfolio,
                market_data=self.market_data,
                scenarios=(),
                valuation_date=self.today,
            )

    def test_scenarios_must_be_a_tuple(self):
        with self.assertRaises(ValueError):
            compare_stress_scenarios(
                self.portfolio,
                market_data=self.market_data,
                scenarios=[
                    StressScenario("neutral", 0.0, 0.0)
                ],
                valuation_date=self.today,
            )

    def test_invalid_scenario_type_is_rejected(self):
        with self.assertRaises(ValueError):
            compare_stress_scenarios(
                self.portfolio,
                market_data=self.market_data,
                scenarios=("not a scenario",),
                valuation_date=self.today,
            )

    def test_empty_portfolio_is_supported(self):
        scenarios = (
            StressScenario("neutral", 0.0, 0.0),
            StressScenario("bullish", 5.0, 0.0),
        )

        result = compare_stress_scenarios(
            Portfolio(),
            market_data={},
            scenarios=scenarios,
            valuation_date=self.today,
        )

        self.assertEqual(result.position_count, 0)
        self.assertEqual(result.current_value, 0.0)

        for entry in result.comparisons:
            self.assertEqual(entry.pnl_change, 0.0)
            self.assertIsNone(
                entry.pnl_pct_of_current_value
            )

    def test_missing_market_data_is_rejected(self):
        with self.assertRaises(ValueError):
            compare_stress_scenarios(
                self.portfolio,
                market_data={},
                scenarios=self.scenarios,
                valuation_date=self.today,
            )


if __name__ == "__main__":
    unittest.main()
