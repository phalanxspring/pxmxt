
from datetime import datetime, timedelta, timezone
import unittest

from app.monitoring.change_detection import (
    compare_monitoring_snapshots,
)
from app.monitoring.models import (
    AlertCategory,
    AlertChangeType,
    AlertSeverity,
    PortfolioAlert,
    PortfolioMonitoringResult,
)


class TestPortfolioChangeDetection(unittest.TestCase):
    def setUp(self):
        self.timestamp = datetime(
            2026, 12, 3, 12, 0, tzinfo=timezone.utc
        )
        self.later = self.timestamp + timedelta(minutes=5)

    def make_alert(
        self,
        *,
        alert_id="alert-1",
        metric="Absolute delta",
        category=AlertCategory.GREEK_EXPOSURE,
        severity=AlertSeverity.WARNING,
        observed=150.0,
        threshold=100.0,
        underlying=None,
        position=None,
    ):
        return PortfolioAlert(
            alert_id=alert_id,
            category=category,
            severity=severity,
            metric=metric,
            message=f"{metric} test alert",
            observed_value=observed,
            threshold_value=threshold,
            underlying_symbol=underlying,
            position_id=position,
            created_at=self.timestamp,
        )

    def make_snapshot(self, alerts, evaluated_at):
        alerts = tuple(alerts)

        return PortfolioMonitoringResult(
            evaluated_at=evaluated_at,
            alert_count=len(alerts),
            critical_count=sum(
                alert.severity == AlertSeverity.CRITICAL
                for alert in alerts
            ),
            warning_count=sum(
                alert.severity == AlertSeverity.WARNING
                for alert in alerts
            ),
            info_count=sum(
                alert.severity == AlertSeverity.INFO
                for alert in alerts
            ),
            alerts=alerts,
        )

    def compare(self, previous_alerts, current_alerts):
        previous = self.make_snapshot(
            previous_alerts, self.timestamp
        )
        current = self.make_snapshot(
            current_alerts, self.later
        )

        return compare_monitoring_snapshots(previous, current)

    def test_new_alert_is_detected(self):
        alert = self.make_alert()

        result = self.compare([], [alert])

        self.assertEqual(result.change_count, 1)
        self.assertEqual(result.new_count, 1)
        self.assertEqual(
            result.changes[0].change_type,
            AlertChangeType.NEW,
        )
        self.assertIsNone(result.changes[0].previous_alert)
        self.assertEqual(result.changes[0].current_alert, alert)

    def test_resolved_alert_is_detected(self):
        alert = self.make_alert()

        result = self.compare([alert], [])

        self.assertEqual(result.change_count, 1)
        self.assertEqual(result.resolved_count, 1)
        self.assertEqual(
            result.changes[0].change_type,
            AlertChangeType.RESOLVED,
        )
        self.assertEqual(result.changes[0].previous_alert, alert)
        self.assertIsNone(result.changes[0].current_alert)

    def test_severity_worsening_is_detected(self):
        previous = self.make_alert(
            severity=AlertSeverity.WARNING
        )
        current = self.make_alert(
            alert_id="alert-2",
            severity=AlertSeverity.CRITICAL,
        )

        result = self.compare([previous], [current])

        self.assertEqual(result.worsened_count, 1)
        self.assertEqual(
            result.changes[0].change_type,
            AlertChangeType.WORSENED,
        )

    def test_severity_improvement_is_detected(self):
        previous = self.make_alert(
            severity=AlertSeverity.CRITICAL
        )
        current = self.make_alert(
            alert_id="alert-2",
            severity=AlertSeverity.WARNING,
        )

        result = self.compare([previous], [current])

        self.assertEqual(result.improved_count, 1)
        self.assertEqual(
            result.changes[0].change_type,
            AlertChangeType.IMPROVED,
        )

    def test_increased_exposure_is_detected(self):
        previous = self.make_alert(observed=120.0)
        current = self.make_alert(
            alert_id="alert-2",
            observed=160.0,
        )

        result = self.compare([previous], [current])

        self.assertEqual(result.worsened_count, 1)
        self.assertEqual(
            result.changes[0].change_type,
            AlertChangeType.WORSENED,
        )
        self.assertIn("120.0000", result.changes[0].message)
        self.assertIn("160.0000", result.changes[0].message)

    def test_decreased_exposure_is_detected(self):
        previous = self.make_alert(observed=160.0)
        current = self.make_alert(
            alert_id="alert-2",
            observed=120.0,
        )

        result = self.compare([previous], [current])

        self.assertEqual(result.improved_count, 1)
        self.assertEqual(
            result.changes[0].change_type,
            AlertChangeType.IMPROVED,
        )

    def test_metric_aware_numerical_change_classification(self):
        cases = (
            ("Stress loss: Market decline", 100.0, 80.0,
             AlertChangeType.IMPROVED),
            ("Stress loss: Market decline", 80.0, 100.0,
             AlertChangeType.WORSENED),
            ("SPY defined-risk concentration", 30.0, 20.0,
             AlertChangeType.IMPROVED),
            ("SPY defined-risk concentration", 20.0, 30.0,
             AlertChangeType.WORSENED),
            ("Position POSITION-1 defined-risk concentration",
             25.0, 15.0, AlertChangeType.IMPROVED),
            ("Position POSITION-1 defined-risk concentration",
             15.0, 25.0, AlertChangeType.WORSENED),
            ("Total maximum loss", 500.0, 400.0,
             AlertChangeType.IMPROVED),
            ("Total maximum loss", 400.0, 500.0,
             AlertChangeType.WORSENED),
        )

        for metric, previous_value, current_value, expected in cases:
            with self.subTest(metric=metric, expected=expected):
                previous = self.make_alert(
                    metric=metric,
                    observed=previous_value,
                )
                current = self.make_alert(
                    metric=metric,
                    observed=current_value,
                )

                result = self.compare([previous], [current])

                self.assertEqual(result.change_count, 1)
                self.assertEqual(
                    result.changes[0].change_type,
                    expected,
                )

    def test_stable_alert_produces_no_change(self):
        previous = self.make_alert(
            alert_id="old-id",
            observed=150.0,
        )
        current = self.make_alert(
            alert_id="new-id",
            observed=150.0,
        )

        result = self.compare([previous], [current])

        self.assertEqual(result.change_count, 0)
        self.assertEqual(result.changes, ())

    def test_different_underlyings_are_distinct_alerts(self):
        spy_alert = self.make_alert(underlying="SPY")
        qqq_alert = self.make_alert(underlying="QQQ")

        result = self.compare([spy_alert], [qqq_alert])

        self.assertEqual(result.new_count, 1)
        self.assertEqual(result.resolved_count, 1)

    def test_different_positions_are_distinct_alerts(self):
        first = self.make_alert(position="POSITION-1")
        second = self.make_alert(
            alert_id="alert-2",
            position="POSITION-2",
        )

        result = self.compare([first], [second])

        self.assertEqual(result.new_count, 1)
        self.assertEqual(result.resolved_count, 1)

    def test_multiple_change_counts_are_correct(self):
        old_warning = self.make_alert(
            metric="Absolute delta",
            severity=AlertSeverity.WARNING,
        )
        old_critical = self.make_alert(
            alert_id="alert-2",
            metric="Absolute vega",
            category=AlertCategory.GREEK_EXPOSURE,
            severity=AlertSeverity.CRITICAL,
        )
        old_resolved = self.make_alert(
            alert_id="alert-3",
            metric="Total maximum loss",
            category=AlertCategory.RISK_LIMIT,
        )

        new_critical = self.make_alert(
            alert_id="alert-4",
            metric="Absolute delta",
            severity=AlertSeverity.CRITICAL,
        )
        new_warning = self.make_alert(
            alert_id="alert-5",
            metric="Absolute vega",
            severity=AlertSeverity.WARNING,
        )
        new_alert = self.make_alert(
            alert_id="alert-6",
            metric="Absolute gamma",
        )

        result = self.compare(
            [old_warning, old_critical, old_resolved],
            [new_critical, new_warning, new_alert],
        )

        self.assertEqual(result.change_count, 4)
        self.assertEqual(result.new_count, 1)
        self.assertEqual(result.worsened_count, 1)
        self.assertEqual(result.improved_count, 1)
        self.assertEqual(result.resolved_count, 1)

    def test_duplicate_identity_in_previous_snapshot_is_rejected(self):
        first = self.make_alert(
            alert_id="alert-1",
            observed=120.0,
        )
        duplicate = self.make_alert(
            alert_id="alert-2",
            observed=150.0,
        )

        with self.assertRaisesRegex(
            ValueError,
            "previous snapshot contains duplicate alert identity",
        ):
            self.compare([first, duplicate], [])

    def test_duplicate_identity_in_current_snapshot_is_rejected(self):
        first = self.make_alert(
            alert_id="alert-1",
            observed=120.0,
        )
        duplicate = self.make_alert(
            alert_id="alert-2",
            observed=150.0,
        )

        with self.assertRaisesRegex(
            ValueError,
            "current snapshot contains duplicate alert identity",
        ):
            self.compare([], [first, duplicate])

    def test_same_timestamp_is_rejected(self):
        snapshot = self.make_snapshot([], self.timestamp)

        with self.assertRaises(ValueError):
            compare_monitoring_snapshots(snapshot, snapshot)

    def test_earlier_current_snapshot_is_rejected(self):
        previous = self.make_snapshot([], self.later)
        current = self.make_snapshot([], self.timestamp)

        with self.assertRaises(ValueError):
            compare_monitoring_snapshots(previous, current)

    def test_invalid_snapshot_type_is_rejected(self):
        valid = self.make_snapshot([], self.timestamp)

        with self.assertRaises(TypeError):
            compare_monitoring_snapshots("invalid", valid)

        with self.assertRaises(TypeError):
            compare_monitoring_snapshots(valid, "invalid")


if __name__ == "__main__":
    unittest.main()
