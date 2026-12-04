
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import unittest

from app.analytics.portfolio import (
    OpenPosition,
    OptionLeg,
    Portfolio,
)
from app.analytics.portfolio_risk_report import (
    RiskLimitConfig,
    build_portfolio_risk_report,
)
from app.monitoring.engine import monitor_portfolio_risk
from app.monitoring.models import (
    AlertCategory,
    AlertSeverity,
)


class TestPortfolioMonitoring(unittest.TestCase):
    def setUp(self):
        self.today = date(2026, 12, 3)
        self.expiration = self.today + timedelta(days=30)

        self.portfolio = Portfolio(
            positions=(
                OpenPosition(
                    position_id="SPY-LONG",
                    strategy="long_call",
                    legs=(
                        OptionLeg(
                            underlying_symbol="SPY",
                            option_type="call",
                            side="long",
                            strike=600,
                            expiration=self.expiration,
                            quantity=1,
                            entry_price=5,
                        ),
                    ),
                ),
            )
        )

        self.market_data = {
            f"SPY|call|600|{self.expiration.isoformat()}": {
                "spot": 605,
                "volatility": 0.20,
                "risk_free_rate": 0.04,
                "dividend_yield": 0.01,
            }
        }

        self.timestamp = datetime(
            2026, 12, 3, 12, 0, tzinfo=timezone.utc
        )

    def make_report(self, limits=None):
        return build_portfolio_risk_report(
            self.portfolio,
            market_data=self.market_data,
            limits=limits or RiskLimitConfig(),
            valuation_date=self.today,
        )

    def test_pass_checks_do_not_generate_alerts(self):
        report = self.make_report(
            RiskLimitConfig(
                max_total_max_loss=10000,
                max_total_capital_at_risk=10000,
                max_buying_power_requirement=10000,
                max_abs_delta=10000,
                max_abs_gamma=10000,
                max_abs_vega=100000,
                max_abs_rho=10000,
            )
        )

        # Isolate PASS handling from the portfolio's actual risk limits.
        report = replace(
            report,
            checks=tuple(
                replace(check, status="PASS")
                for check in report.checks
            ),
        )

        result = monitor_portfolio_risk(
            report, evaluated_at=self.timestamp
        )

        self.assertEqual(result.alert_count, 0)
        self.assertEqual(result.critical_count, 0)
        self.assertEqual(result.warning_count, 0)
        self.assertEqual(result.info_count, 0)
        self.assertEqual(result.alerts, ())

    def test_breach_generates_critical_alert(self):
        report = self.make_report(
            RiskLimitConfig(max_total_max_loss=100)
        )

        result = monitor_portfolio_risk(
            report, evaluated_at=self.timestamp
        )

        self.assertGreaterEqual(result.critical_count, 1)

        alert = next(
            alert
            for alert in result.alerts
            if alert.metric == "Total maximum loss"
        )

        self.assertEqual(alert.severity, AlertSeverity.CRITICAL)
        self.assertEqual(alert.category, AlertCategory.RISK_LIMIT)
        self.assertEqual(alert.observed_value, 500)

    def test_warning_generates_warning_alert(self):
        report = self.make_report(
            RiskLimitConfig(
                max_total_max_loss=600,
                warning_threshold_pct=80,
            )
        )

        result = monitor_portfolio_risk(
            report, evaluated_at=self.timestamp
        )

        alert = next(
            alert
            for alert in result.alerts
            if alert.metric == "Total maximum loss"
        )

        self.assertEqual(alert.severity, AlertSeverity.WARNING)

    def test_concentration_metric_gets_concentration_category(self):
        report = self.make_report(
            RiskLimitConfig(max_underlying_risk_pct=40)
        )

        result = monitor_portfolio_risk(
            report, evaluated_at=self.timestamp
        )

        alert = next(
            alert
            for alert in result.alerts
            if "concentration" in alert.metric.lower()
        )

        self.assertEqual(
            alert.category, AlertCategory.CONCENTRATION
        )
        self.assertEqual(alert.severity, AlertSeverity.CRITICAL)

    def test_greek_metric_gets_greek_category(self):
        report = self.make_report(
            RiskLimitConfig(max_abs_delta=1)
        )

        result = monitor_portfolio_risk(
            report, evaluated_at=self.timestamp
        )

        alert = next(
            alert
            for alert in result.alerts
            if "delta" in alert.metric.lower()
        )

        self.assertEqual(
            alert.category, AlertCategory.GREEK_EXPOSURE
        )

    def test_alerts_are_sorted_by_severity(self):
        report = self.make_report(
            RiskLimitConfig(
                max_total_max_loss=600,
                max_total_capital_at_risk=600,
                warning_threshold_pct=80,
                max_abs_delta=1,
            )
        )

        result = monitor_portfolio_risk(
            report, evaluated_at=self.timestamp
        )

        severities = [alert.severity for alert in result.alerts]

        priority = {
            AlertSeverity.CRITICAL: 0,
            AlertSeverity.WARNING: 1,
            AlertSeverity.INFO: 2,
        }

        self.assertEqual(
            severities,
            sorted(severities, key=priority.__getitem__),
        )

    def test_result_counts_match_alerts(self):
        report = self.make_report(
            RiskLimitConfig(max_total_max_loss=100)
        )

        result = monitor_portfolio_risk(
            report, evaluated_at=self.timestamp
        )

        self.assertEqual(result.alert_count, len(result.alerts))
        self.assertEqual(
            result.critical_count,
            sum(
                a.severity == AlertSeverity.CRITICAL
                for a in result.alerts
            ),
        )
        self.assertEqual(
            result.warning_count,
            sum(
                a.severity == AlertSeverity.WARNING
                for a in result.alerts
            ),
        )

    def test_naive_evaluation_timestamp_is_rejected(self):
        report = self.make_report()

        with self.assertRaises(ValueError):
            monitor_portfolio_risk(
                report,
                evaluated_at=datetime(2026, 12, 3, 12, 0),
            )

    def test_invalid_report_type_is_rejected(self):
        with self.assertRaises(TypeError):
            monitor_portfolio_risk("not a report")

    def test_unsupported_check_status_is_rejected(self):
        report = self.make_report()

        invalid_check = replace(
            report.checks[0],
            status="UNKNOWN",
        )
        invalid_report = replace(
            report,
            checks=(invalid_check, *report.checks[1:]),
        )

        with self.assertRaises(ValueError):
            monitor_portfolio_risk(invalid_report)


if __name__ == "__main__":
    unittest.main()
