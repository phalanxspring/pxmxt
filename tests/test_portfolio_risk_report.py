
import unittest
from datetime import date, timedelta

from app.analytics.portfolio import (
    OptionLeg,
    OpenPosition,
    Portfolio,
)

from app.analytics.stress import StressScenario

from app.analytics.portfolio_risk_report import (
    RiskLimitConfig,
    RiskCheck,
    PortfolioRiskReport,
    build_portfolio_risk_report,
)


class TestPortfolioRiskReport(unittest.TestCase):

    def setUp(self):
        self.today = date(2026, 12, 3)
        self.expiration = self.today + timedelta(days=30)

        self.spy = self.make_long_call(
            "SPY-1",
            "SPY",
            600.0,
            5.0,
        )

        self.qqq = self.make_long_call(
            "QQQ-1",
            "QQQ",
            400.0,
            5.0,
        )

        self.portfolio = Portfolio(
            positions=(self.spy, self.qqq)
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
    ):
        leg = OptionLeg(
            underlying_symbol=symbol,
            option_type="call",
            side="short",
            strike=strike,
            expiration=self.expiration,
            quantity=1,
            multiplier=100,
            entry_price=premium,
        )

        return OpenPosition(
            position_id=position_id,
            strategy="short_call",
            legs=(leg,),
        )

    def permissive_limits(self, *, max_stress_loss=10000):
        return RiskLimitConfig(
            max_total_max_loss=10000,
            max_total_capital_at_risk=10000,
            max_buying_power_requirement=10000,
            max_abs_delta=10000,
            max_abs_gamma=10000,
            max_abs_vega=100000,
            max_abs_rho=10000,
            max_underlying_risk_pct=100,
            max_position_risk_pct=100,
            max_stress_loss=max_stress_loss,
            warning_threshold_pct=80,
        )

    def test_returns_portfolio_risk_report(self):
        result = build_portfolio_risk_report(
            self.portfolio,
            market_data=self.market_data,
            limits=self.permissive_limits(),
            valuation_date=self.today,
        )

        self.assertIsInstance(result, PortfolioRiskReport)

    def test_report_contains_all_risk_components(self):
        result = build_portfolio_risk_report(
            self.portfolio,
            market_data=self.market_data,
            limits=self.permissive_limits(),
            valuation_date=self.today,
        )

        self.assertEqual(result.portfolio_risk.position_count, 2)
        self.assertEqual(len(result.portfolio_exposure), 2)
        self.assertEqual(result.concentration.underlying_count, 2)

        self.assertIsNotNone(result.portfolio_greeks)
        self.assertIsNone(result.scenario_comparison)

    def test_report_passes_when_all_limits_are_satisfied(self):
        result = build_portfolio_risk_report(
            self.portfolio,
            market_data=self.market_data,
            limits=self.permissive_limits(),
            valuation_date=self.today,
        )

        self.assertEqual(result.overall_status, "PASS")

        self.assertTrue(
            all(check.status == "PASS" for check in result.checks)
        )

    def test_unlimited_risk_always_causes_breach(self):
        portfolio = Portfolio(
            positions=(
                self.spy,
                self.make_short_call(
                    "QQQ-SHORT",
                    "QQQ",
                    400.0,
                    3.0,
                ),
            )
        )

        result = build_portfolio_risk_report(
            portfolio,
            market_data=self.market_data,
            limits=self.permissive_limits(),
            valuation_date=self.today,
        )

        self.assertEqual(result.overall_status, "BREACH")

        self.assertTrue(
            any(
                check.metric == "Unlimited or unquantified position risk"
                and check.status == "BREACH"
                for check in result.checks
            )
        )

    def test_maximum_loss_breach(self):
        limits = RiskLimitConfig(
            max_total_max_loss=900,
            max_underlying_risk_pct=100,
            max_position_risk_pct=100,
        )

        result = build_portfolio_risk_report(
            self.portfolio,
            market_data=self.market_data,
            limits=limits,
            valuation_date=self.today,
        )

        self.assertEqual(result.overall_status, "BREACH")

        check = next(
            check
            for check in result.checks
            if check.metric == "Total maximum loss"
        )

        self.assertEqual(check.status, "BREACH")
        self.assertAlmostEqual(check.observed, 1000.0)

    def test_maximum_loss_warning(self):
        limits = RiskLimitConfig(
            max_total_max_loss=1200,
            max_underlying_risk_pct=100,
            max_position_risk_pct=100,
        )

        result = build_portfolio_risk_report(
            self.portfolio,
            market_data=self.market_data,
            limits=limits,
            valuation_date=self.today,
        )

        check = next(
            check
            for check in result.checks
            if check.metric == "Total maximum loss"
        )

        self.assertEqual(check.status, "WARNING")
        self.assertEqual(result.overall_status, "WARNING")

    def test_greek_limit_breach(self):
        limits = RiskLimitConfig(
            max_abs_delta=0.01,
            max_underlying_risk_pct=100,
            max_position_risk_pct=100,
        )

        result = build_portfolio_risk_report(
            self.portfolio,
            market_data=self.market_data,
            limits=limits,
            valuation_date=self.today,
        )

        check = next(
            check
            for check in result.checks
            if check.metric == "Absolute delta"
        )

        self.assertEqual(check.status, "BREACH")
        self.assertEqual(result.overall_status, "BREACH")

    def test_underlying_concentration_breach(self):
        portfolio = Portfolio(
            positions=(
                self.spy,
                self.make_long_call(
                    "SPY-2",
                    "SPY",
                    610.0,
                    5.0,
                ),
                self.qqq,
            )
        )

        market_data = dict(self.market_data)

        market_data[
            f"SPY|call|610.0|{self.expiration.isoformat()}"
        ] = {
            "spot": 605.0,
            "volatility": 0.20,
            "risk_free_rate": 0.04,
            "dividend_yield": 0.01,
        }

        limits = RiskLimitConfig(
            max_underlying_risk_pct=60,
            max_position_risk_pct=100,
        )

        result = build_portfolio_risk_report(
            portfolio,
            market_data=market_data,
            limits=limits,
            valuation_date=self.today,
        )

        self.assertEqual(result.overall_status, "BREACH")

        self.assertTrue(
            any(
                check.metric == "SPY defined-risk concentration"
                and check.status == "BREACH"
                for check in result.checks
            )
        )

    def test_position_concentration_breach(self):
        portfolio = Portfolio(
            positions=(
                self.make_long_call(
                    "SPY-LARGE",
                    "SPY",
                    600.0,
                    9.0,
                ),
                self.qqq,
            )
        )

        limits = RiskLimitConfig(
            max_underlying_risk_pct=100,
            max_position_risk_pct=60,
        )

        result = build_portfolio_risk_report(
            portfolio,
            market_data=self.market_data,
            limits=limits,
            valuation_date=self.today,
        )

        self.assertEqual(result.overall_status, "BREACH")

        self.assertTrue(
            any(
                "SPY-LARGE" in check.metric
                and check.status == "BREACH"
                for check in result.checks
            )
        )

    def test_stress_scenario_is_included(self):
        scenarios = (
            StressScenario(
                name="market_drop",
                underlying_change_pct=-10.0,
                volatility_change=0.10,
            ),
        )

        result = build_portfolio_risk_report(
            self.portfolio,
            market_data=self.market_data,
            limits=self.permissive_limits(),
            stress_scenarios=scenarios,
            valuation_date=self.today,
        )

        self.assertIsNotNone(result.scenario_comparison)
        self.assertEqual(
            result.scenario_comparison.scenario_count,
            1,
        )

    def test_stress_loss_limit_breach(self):
        scenarios = (
            StressScenario(
                name="severe_decline",
                underlying_change_pct=-20.0,
                volatility_change=0.0,
            ),
        )

        limits = RiskLimitConfig(
            max_underlying_risk_pct=100,
            max_position_risk_pct=100,
            max_stress_loss=1.0,
        )

        result = build_portfolio_risk_report(
            self.portfolio,
            market_data=self.market_data,
            limits=limits,
            stress_scenarios=scenarios,
            valuation_date=self.today,
        )

        self.assertEqual(result.overall_status, "BREACH")

        self.assertTrue(
            any(
                check.metric == "Stress loss: severe_decline"
                and check.status == "BREACH"
                for check in result.checks
            )
        )

    def test_stress_scenario_without_stress_limit_is_not_checked(self):
        scenarios = (
            StressScenario(
                name="market_drop",
                underlying_change_pct=-10.0,
                volatility_change=0.10,
            ),
        )

        result = build_portfolio_risk_report(
            self.portfolio,
            market_data=self.market_data,
            limits=self.permissive_limits(max_stress_loss=None),
            stress_scenarios=scenarios,
            valuation_date=self.today,
        )

        self.assertFalse(
            any(
                check.metric.startswith("Stress loss:")
                for check in result.checks
            )
        )

    def test_missing_market_data_is_rejected(self):
        with self.assertRaises(ValueError):
            build_portfolio_risk_report(
                self.portfolio,
                market_data={},
                limits=self.permissive_limits(),
                valuation_date=self.today,
            )

    def test_invalid_portfolio_is_rejected(self):
        with self.assertRaises(ValueError):
            build_portfolio_risk_report(
                None,
                market_data={},
            )

    def test_invalid_stress_scenario_collection_is_rejected(self):
        with self.assertRaises(ValueError):
            build_portfolio_risk_report(
                self.portfolio,
                market_data=self.market_data,
                stress_scenarios=[
                    StressScenario("invalid", 0.0, 0.0)
                ],
                valuation_date=self.today,
            )

    def test_invalid_limit_configuration_is_rejected(self):
        for kwargs in (
            {"max_total_max_loss": -1},
            {"max_abs_delta": float("nan")},
            {"max_stress_loss": float("inf")},
            {"max_underlying_risk_pct": 101},
            {"max_position_risk_pct": -1},
            {"warning_threshold_pct": 0},
            {"warning_threshold_pct": 101},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    RiskLimitConfig(**kwargs)

    def test_empty_portfolio_can_pass(self):
        result = build_portfolio_risk_report(
            Portfolio(),
            market_data={},
            limits=self.permissive_limits(),
            valuation_date=self.today,
        )

        self.assertEqual(result.overall_status, "PASS")
        self.assertEqual(result.portfolio_risk.position_count, 0)
        self.assertEqual(result.portfolio_greeks.delta, 0.0)
        self.assertEqual(result.portfolio_exposure, ())


if __name__ == "__main__":
    unittest.main()
