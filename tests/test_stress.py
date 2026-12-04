
import unittest
from datetime import date, timedelta

from app.analytics.portfolio import (
    OptionLeg,
    OpenPosition,
    Portfolio,
)

from app.analytics.stress import (
    DEFAULT_STRESS_SCENARIOS,
    StressScenario,
    UnderlyingStress,
    MultiUnderlyingStressScenario,
    stress_test_portfolio,
    stress_test_portfolio_multi,
)


class TestStressScenario(unittest.TestCase):

    def test_default_scenarios(self):
        self.assertEqual(len(DEFAULT_STRESS_SCENARIOS), 7)

    def test_rejects_underlying_loss_of_100_percent(self):
        with self.assertRaises(ValueError):
            StressScenario("invalid", -100.0, 0.10)

    def test_rejects_negative_days_forward(self):
        with self.assertRaises(ValueError):
            StressScenario("invalid", 0.0, 0.0, -1)

    def test_rejects_non_finite_values(self):
        with self.assertRaises(ValueError):
            StressScenario("invalid", float("nan"), 0.0)


class TestPortfolioStress(unittest.TestCase):

    def setUp(self):
        self.today = date(2026, 12, 3)
        self.expiration = self.today + timedelta(days=30)

        self.long_call = OptionLeg(
            underlying_symbol="SPY",
            option_type="call",
            side="long",
            strike=600.0,
            expiration=self.expiration,
            quantity=1,
            multiplier=100,
            entry_price=5.0,
        )

        self.short_call = OptionLeg(
            underlying_symbol="SPY",
            option_type="call",
            side="short",
            strike=610.0,
            expiration=self.expiration,
            quantity=1,
            multiplier=100,
            entry_price=2.0,
        )

        self.position = OpenPosition(
            position_id="SPY-CALL-SPREAD-001",
            strategy="bull_call",
            legs=(self.long_call, self.short_call),
        )

        self.portfolio = Portfolio(
            positions=(self.position,)
        )

        self.market_data = {
            "SPY|call|600.0|" + self.expiration.isoformat(): {
                "spot": 605.0,
                "volatility": 0.20,
                "risk_free_rate": 0.04,
                "dividend_yield": 0.01,
            },
            "SPY|call|610.0|" + self.expiration.isoformat(): {
                "spot": 605.0,
                "volatility": 0.22,
                "risk_free_rate": 0.04,
                "dividend_yield": 0.01,
            },
        }

    def test_neutral_scenario_has_zero_pnl_change(self):
        scenario = StressScenario(
            "neutral",
            underlying_change_pct=0.0,
            volatility_change=0.0,
        )

        result = stress_test_portfolio(
            self.portfolio,
            market_data=self.market_data,
            scenario=scenario,
            valuation_date=self.today,
        )

        self.assertAlmostEqual(result.pnl_change, 0.0)
        self.assertEqual(result.position_count, 1)

    def test_bullish_scenario_changes_option_values(self):
        scenario = StressScenario(
            "bullish",
            underlying_change_pct=5.0,
            volatility_change=-0.05,
        )

        result = stress_test_portfolio(
            self.portfolio,
            market_data=self.market_data,
            scenario=scenario,
            valuation_date=self.today,
        )

        self.assertGreater(result.pnl_change, 0.0)
        self.assertEqual(len(result.position_results), 1)
        self.assertEqual(
            len(result.position_results[0].leg_results),
            2,
        )

    def test_bearish_scenario_changes_option_values(self):
        scenario = StressScenario(
            "bearish",
            underlying_change_pct=-5.0,
            volatility_change=0.10,
        )

        result = stress_test_portfolio(
            self.portfolio,
            market_data=self.market_data,
            scenario=scenario,
            valuation_date=self.today,
        )

        self.assertLess(result.pnl_change, 0.0)

    def test_long_and_short_direction_are_applied(self):
        scenario = StressScenario(
            "bullish",
            underlying_change_pct=5.0,
            volatility_change=0.0,
        )

        result = stress_test_portfolio(
            self.portfolio,
            market_data=self.market_data,
            scenario=scenario,
            valuation_date=self.today,
        )

        legs = result.position_results[0].leg_results

        self.assertGreater(
            legs[0].pnl_change,
            0.0,
        )

        self.assertLess(
            legs[1].pnl_change,
            0.0,
        )

    def test_contract_multiplier_and_quantity_are_applied(self):
        doubled_leg = OptionLeg(
            underlying_symbol="SPY",
            option_type="call",
            side="long",
            strike=600.0,
            expiration=self.expiration,
            quantity=2,
            multiplier=100,
            entry_price=5.0,
        )

        doubled_position = OpenPosition(
            position_id="SPY-LONG-CALL-DOUBLE",
            strategy="long_call",
            legs=(doubled_leg,),
        )

        doubled_portfolio = Portfolio(
            positions=(doubled_position,)
        )

        scenario = StressScenario(
            "bullish",
            underlying_change_pct=5.0,
            volatility_change=0.0,
        )

        result = stress_test_portfolio(
            doubled_portfolio,
            market_data=self.market_data,
            scenario=scenario,
            valuation_date=self.today,
        )

        single_result = stress_test_portfolio(
            Portfolio(
                positions=(
                    OpenPosition(
                        position_id="SPY-LONG-CALL-SINGLE",
                        strategy="long_call",
                        legs=(self.long_call,),
                    ),
                )
            ),
            market_data=self.market_data,
            scenario=scenario,
            valuation_date=self.today,
        )

        self.assertAlmostEqual(
            result.pnl_change,
            single_result.pnl_change * 2,
        )

    def test_missing_market_data_is_rejected(self):
        with self.assertRaises(ValueError):
            stress_test_portfolio(
                self.portfolio,
                market_data={},
                scenario=StressScenario("neutral", 0.0, 0.0),
                valuation_date=self.today,
            )

    def test_nonpositive_stressed_volatility_is_rejected(self):
        scenario = StressScenario(
            "invalid_volatility",
            underlying_change_pct=0.0,
            volatility_change=-0.50,
        )

        with self.assertRaises(ValueError):
            stress_test_portfolio(
                self.portfolio,
                market_data=self.market_data,
                scenario=scenario,
                valuation_date=self.today,
            )

    def test_expiration_uses_intrinsic_value(self):
        expiration_day = StressScenario(
            "expiration",
            underlying_change_pct=0.0,
            volatility_change=0.0,
            days_forward=30,
        )

        result = stress_test_portfolio(
            self.portfolio,
            market_data=self.market_data,
            scenario=expiration_day,
            valuation_date=self.today,
        )

        self.assertEqual(
            result.position_results[0].leg_results[0].stressed_option_price,
            5.0,
        )

        self.assertEqual(
            result.position_results[0].leg_results[1].stressed_option_price,
            0.0,
        )

    def test_empty_portfolio_returns_zero(self):
        result = stress_test_portfolio(
            Portfolio(),
            market_data={},
            scenario=StressScenario("neutral", 0.0, 0.0),
            valuation_date=self.today,
        )

        self.assertEqual(result.position_count, 0)
        self.assertEqual(result.current_value, 0.0)
        self.assertEqual(result.stressed_value, 0.0)
        self.assertEqual(result.pnl_change, 0.0)


class TestMultiUnderlyingStress(unittest.TestCase):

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

    def test_independent_underlying_shocks(self):
        scenario = MultiUnderlyingStressScenario(
            name="mixed_market",
            underlying_stresses=(
                UnderlyingStress("SPY", 5.0, 0.0),
                UnderlyingStress("QQQ", -5.0, 0.0),
            ),
        )

        result = stress_test_portfolio_multi(
            self.portfolio,
            market_data=self.market_data,
            scenario=scenario,
            valuation_date=self.today,
        )

        self.assertEqual(result.position_count, 2)
        self.assertEqual(len(result.underlying_results), 2)

        results_by_symbol = {
            item.underlying_symbol: item
            for item in result.underlying_results
        }

        self.assertGreater(
            results_by_symbol["SPY"].pnl_change,
            0.0,
        )

        self.assertLess(
            results_by_symbol["QQQ"].pnl_change,
            0.0,
        )

    def test_portfolio_totals_equal_underlying_totals(self):
        scenario = MultiUnderlyingStressScenario(
            name="mixed_market",
            underlying_stresses=(
                UnderlyingStress("SPY", 5.0, 0.0),
                UnderlyingStress("QQQ", -5.0, 0.0),
            ),
        )

        result = stress_test_portfolio_multi(
            self.portfolio,
            market_data=self.market_data,
            scenario=scenario,
            valuation_date=self.today,
        )

        self.assertAlmostEqual(
            result.current_value,
            sum(
                item.current_value
                for item in result.underlying_results
            ),
        )

        self.assertAlmostEqual(
            result.stressed_value,
            sum(
                item.stressed_value
                for item in result.underlying_results
            ),
        )

        self.assertAlmostEqual(
            result.pnl_change,
            sum(
                item.pnl_change
                for item in result.underlying_results
            ),
        )

    def test_underlying_position_counts(self):
        scenario = MultiUnderlyingStressScenario(
            name="neutral",
            underlying_stresses=(
                UnderlyingStress("SPY", 0.0, 0.0),
                UnderlyingStress("QQQ", 0.0, 0.0),
            ),
        )

        result = stress_test_portfolio_multi(
            self.portfolio,
            market_data=self.market_data,
            scenario=scenario,
            valuation_date=self.today,
        )

        results_by_symbol = {
            item.underlying_symbol: item
            for item in result.underlying_results
        }

        self.assertEqual(
            results_by_symbol["SPY"].position_count,
            1,
        )

        self.assertEqual(
            results_by_symbol["QQQ"].position_count,
            1,
        )

    def test_missing_underlying_stress_is_rejected(self):
        scenario = MultiUnderlyingStressScenario(
            name="incomplete",
            underlying_stresses=(
                UnderlyingStress("SPY", 5.0, 0.0),
            ),
        )

        with self.assertRaises(ValueError):
            stress_test_portfolio_multi(
                self.portfolio,
                market_data=self.market_data,
                scenario=scenario,
                valuation_date=self.today,
            )

    def test_nonpositive_stressed_volatility_is_rejected(self):
        scenario = MultiUnderlyingStressScenario(
            name="invalid_volatility",
            underlying_stresses=(
                UnderlyingStress("SPY", 0.0, -0.50),
                UnderlyingStress("QQQ", 0.0, 0.0),
            ),
        )

        with self.assertRaises(ValueError):
            stress_test_portfolio_multi(
                self.portfolio,
                market_data=self.market_data,
                scenario=scenario,
                valuation_date=self.today,
            )

    def test_underlying_symbols_are_normalized(self):
        stress = UnderlyingStress(
            " spy ",
            5.0,
            0.0,
        )

        self.assertEqual(stress.underlying_symbol, "SPY")

    def test_duplicate_underlying_stresses_are_rejected(self):
        with self.assertRaises(ValueError):
            MultiUnderlyingStressScenario(
                name="duplicate",
                underlying_stresses=(
                    UnderlyingStress("SPY", 5.0, 0.0),
                    UnderlyingStress("spy", -5.0, 0.0),
                ),
            )

    def test_neutral_multi_underlying_scenario(self):
        scenario = MultiUnderlyingStressScenario(
            name="neutral",
            underlying_stresses=(
                UnderlyingStress("SPY", 0.0, 0.0),
                UnderlyingStress("QQQ", 0.0, 0.0),
            ),
        )

        result = stress_test_portfolio_multi(
            self.portfolio,
            market_data=self.market_data,
            scenario=scenario,
            valuation_date=self.today,
        )

        self.assertAlmostEqual(result.pnl_change, 0.0)
        self.assertEqual(result.position_count, 2)

    def test_empty_portfolio_returns_zero(self):
        scenario = MultiUnderlyingStressScenario(
            name="neutral",
            underlying_stresses=(
                UnderlyingStress("SPY", 0.0, 0.0),
            ),
        )

        result = stress_test_portfolio_multi(
            Portfolio(),
            market_data={},
            scenario=scenario,
            valuation_date=self.today,
        )

        self.assertEqual(result.position_count, 0)
        self.assertEqual(result.current_value, 0.0)
        self.assertEqual(result.stressed_value, 0.0)
        self.assertEqual(result.pnl_change, 0.0)
        self.assertEqual(result.underlying_results, ())


if __name__ == "__main__":
    unittest.main()
