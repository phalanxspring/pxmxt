
import unittest
from datetime import date, timedelta

from app.analytics.portfolio import (
    OptionLeg,
    OpenPosition,
    Portfolio,
)

from app.analytics.concentration import (
    analyze_portfolio_concentration,
    PortfolioConcentration,
)


class TestPortfolioConcentration(unittest.TestCase):

    def setUp(self):
        self.today = date(2026, 12, 3)
        self.expiration = self.today + timedelta(days=30)

    def make_long_call(
        self,
        position_id,
        symbol,
        strike,
        premium,
        quantity=1,
    ):
        leg = OptionLeg(
            underlying_symbol=symbol,
            option_type="call",
            side="long",
            strike=strike,
            expiration=self.expiration,
            quantity=quantity,
            multiplier=100,
            entry_price=premium,
        )

        return OpenPosition(
            position_id=position_id,
            strategy="long_call",
            legs=(leg,),
        )

    def make_short_call(
        self,
        position_id,
        symbol,
        strike,
        premium,
        quantity=1,
    ):
        leg = OptionLeg(
            underlying_symbol=symbol,
            option_type="call",
            side="short",
            strike=strike,
            expiration=self.expiration,
            quantity=quantity,
            multiplier=100,
            entry_price=premium,
        )

        return OpenPosition(
            position_id=position_id,
            strategy="short_call",
            legs=(leg,),
        )

    def test_returns_concentration_result(self):
        portfolio = Portfolio(
            positions=(
                self.make_long_call(
                    "SPY-1", "SPY", 600, 5
                ),
            )
        )

        result = analyze_portfolio_concentration(portfolio)

        self.assertIsInstance(
            result,
            PortfolioConcentration,
        )

    def test_single_position_concentration(self):
        portfolio = Portfolio(
            positions=(
                self.make_long_call(
                    "SPY-1", "SPY", 600, 5
                ),
            )
        )

        result = analyze_portfolio_concentration(portfolio)

        self.assertEqual(result.position_count, 1)
        self.assertEqual(result.underlying_count, 1)
        self.assertAlmostEqual(result.defined_risk_total, 500)
        self.assertAlmostEqual(
            result.underlying_concentrations[0].share_of_defined_risk_pct,
            100.0,
        )

    def test_multiple_underlyings_are_aggregated(self):
        portfolio = Portfolio(
            positions=(
                self.make_long_call(
                    "SPY-1", "SPY", 600, 5
                ),
                self.make_long_call(
                    "SPY-2", "SPY", 610, 3
                ),
                self.make_long_call(
                    "QQQ-1", "QQQ", 400, 4
                ),
            )
        )

        result = analyze_portfolio_concentration(portfolio)

        self.assertEqual(result.underlying_count, 2)

        by_symbol = {
            entry.underlying_symbol: entry
            for entry in result.underlying_concentrations
        }

        self.assertAlmostEqual(
            by_symbol["SPY"].defined_max_loss,
            800,
        )
        self.assertAlmostEqual(
            by_symbol["QQQ"].defined_max_loss,
            400,
        )

        self.assertEqual(by_symbol["SPY"].position_count, 2)
        self.assertEqual(by_symbol["QQQ"].position_count, 1)

    def test_underlyings_are_ranked_by_risk(self):
        portfolio = Portfolio(
            positions=(
                self.make_long_call(
                    "SPY-1", "SPY", 600, 2
                ),
                self.make_long_call(
                    "QQQ-1", "QQQ", 400, 8
                ),
                self.make_long_call(
                    "IWM-1", "IWM", 200, 4
                ),
            )
        )

        result = analyze_portfolio_concentration(portfolio)

        self.assertEqual(
            [
                entry.underlying_symbol
                for entry in result.underlying_concentrations
            ],
            ["QQQ", "IWM", "SPY"],
        )

    def test_underlying_concentration_warning(self):
        portfolio = Portfolio(
            positions=(
                self.make_long_call(
                    "SPY-1", "SPY", 600, 8
                ),
                self.make_long_call(
                    "QQQ-1", "QQQ", 400, 2
                ),
            )
        )

        result = analyze_portfolio_concentration(
            portfolio,
            max_underlying_risk_pct=70,
        )

        self.assertTrue(
            any("SPY represents" in warning
                for warning in result.warnings)
        )

    def test_position_concentration_warning(self):
        portfolio = Portfolio(
            positions=(
                self.make_long_call(
                    "SPY-LARGE", "SPY", 600, 8
                ),
                self.make_long_call(
                    "QQQ-SMALL", "QQQ", 400, 2
                ),
            )
        )

        result = analyze_portfolio_concentration(
            portfolio,
            max_position_risk_pct=70,
        )

        self.assertTrue(
            any("SPY-LARGE" in warning
                for warning in result.warnings)
        )

    def test_position_concentrations_are_ranked(self):
        portfolio = Portfolio(
            positions=(
                self.make_long_call(
                    "SMALL", "SPY", 600, 2
                ),
                self.make_long_call(
                    "LARGE", "QQQ", 400, 8
                ),
                self.make_long_call(
                    "MEDIUM", "IWM", 200, 4
                ),
            )
        )

        result = analyze_portfolio_concentration(portfolio)

        self.assertEqual(
            [
                entry.position_id
                for entry in result.position_concentrations
            ],
            ["LARGE", "MEDIUM", "SMALL"],
        )

    def test_position_risk_percentages_sum_to_100(self):
        portfolio = Portfolio(
            positions=(
                self.make_long_call(
                    "SPY-1", "SPY", 600, 5
                ),
                self.make_long_call(
                    "QQQ-1", "QQQ", 400, 3
                ),
                self.make_long_call(
                    "IWM-1", "IWM", 200, 2
                ),
            )
        )

        result = analyze_portfolio_concentration(portfolio)

        total = sum(
            entry.share_of_defined_risk_pct
            for entry in result.position_concentrations
        )

        self.assertAlmostEqual(total, 100.0)

    def test_unlimited_risk_position_marks_distribution_incomplete(self):
        portfolio = Portfolio(
            positions=(
                self.make_long_call(
                    "SPY-1", "SPY", 600, 5
                ),
                self.make_short_call(
                    "QQQ-SHORT", "QQQ", 400, 3
                ),
            )
        )

        result = analyze_portfolio_concentration(portfolio)

        self.assertFalse(result.risk_distribution_complete)
        self.assertEqual(result.unquantified_position_count, 1)
        self.assertEqual(result.defined_risk_position_count, 1)

        self.assertTrue(
            any("unquantified maximum loss" in warning
                for warning in result.warnings)
        )

    def test_unlimited_risk_position_has_no_percentage(self):
        portfolio = Portfolio(
            positions=(
                self.make_short_call(
                    "QQQ-SHORT", "QQQ", 400, 3
                ),
            )
        )

        result = analyze_portfolio_concentration(portfolio)

        entry = result.position_concentrations[0]

        self.assertIsNone(entry.max_loss)
        self.assertIsNone(entry.share_of_defined_risk_pct)

    def test_zero_risk_portfolio_has_no_percentages(self):
        portfolio = Portfolio()

        result = analyze_portfolio_concentration(portfolio)

        self.assertEqual(result.position_count, 0)
        self.assertEqual(result.underlying_count, 0)
        self.assertEqual(result.defined_risk_total, 0.0)
        self.assertEqual(result.warnings, ())

    def test_zero_premium_position_has_no_percentage(self):
        portfolio = Portfolio(
            positions=(
                self.make_long_call(
                    "ZERO", "SPY", 600, 0
                ),
            )
        )

        result = analyze_portfolio_concentration(portfolio)

        self.assertEqual(result.defined_risk_total, 0.0)
        self.assertIsNone(
            result.position_concentrations[0].share_of_defined_risk_pct
        )

    def test_thresholds_can_be_set_to_100_percent(self):
        portfolio = Portfolio(
            positions=(
                self.make_long_call(
                    "SPY-1", "SPY", 600, 5
                ),
            )
        )

        result = analyze_portfolio_concentration(
            portfolio,
            max_underlying_risk_pct=100,
            max_position_risk_pct=100,
        )

        self.assertEqual(result.warnings, ())

    def test_invalid_underlying_threshold_is_rejected(self):
        portfolio = Portfolio()

        for value in (-1, 101, float("nan"), float("inf"), True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    analyze_portfolio_concentration(
                        portfolio,
                        max_underlying_risk_pct=value,
                    )

    def test_invalid_position_threshold_is_rejected(self):
        portfolio = Portfolio()

        for value in (-1, 101, float("nan"), float("inf"), True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    analyze_portfolio_concentration(
                        portfolio,
                        max_position_risk_pct=value,
                    )

    def test_invalid_portfolio_is_rejected(self):
        with self.assertRaises(ValueError):
            analyze_portfolio_concentration(None)


if __name__ == "__main__":
    unittest.main()
