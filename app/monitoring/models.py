
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


class AlertSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class AlertCategory(str, Enum):
    RISK_LIMIT = "risk_limit"
    GREEK_EXPOSURE = "greek_exposure"
    CONCENTRATION = "concentration"
    STRESS = "stress"
    PORTFOLIO_CHANGE = "portfolio_change"


class AlertChangeType(str, Enum):
    NEW = "new"
    WORSENED = "worsened"
    IMPROVED = "improved"
    RESOLVED = "resolved"


@dataclass(frozen=True)
class PortfolioAlert:
    alert_id: str
    category: AlertCategory
    severity: AlertSeverity
    metric: str
    message: str
    observed_value: Optional[float] = None
    threshold_value: Optional[float] = None
    underlying_symbol: Optional[str] = None
    position_id: Optional[str] = None
    created_at: datetime = datetime.min.replace(tzinfo=timezone.utc)

    def __post_init__(self) -> None:
        if not self.alert_id.strip():
            raise ValueError("alert_id cannot be empty")

        if not self.metric.strip():
            raise ValueError("metric cannot be empty")

        if not self.message.strip():
            raise ValueError("message cannot be empty")

        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")


@dataclass(frozen=True)
class PortfolioMonitoringResult:
    evaluated_at: datetime
    alert_count: int
    critical_count: int
    warning_count: int
    info_count: int
    alerts: tuple[PortfolioAlert, ...]

    def __post_init__(self) -> None:
        if self.evaluated_at.tzinfo is None:
            raise ValueError("evaluated_at must be timezone-aware")

        if self.alert_count != len(self.alerts):
            raise ValueError("alert_count must match the number of alerts")

        if self.critical_count != sum(
            alert.severity == AlertSeverity.CRITICAL
            for alert in self.alerts
        ):
            raise ValueError("critical_count does not match alerts")

        if self.warning_count != sum(
            alert.severity == AlertSeverity.WARNING
            for alert in self.alerts
        ):
            raise ValueError("warning_count does not match alerts")

        if self.info_count != sum(
            alert.severity == AlertSeverity.INFO
            for alert in self.alerts
        ):
            raise ValueError("info_count does not match alerts")


@dataclass(frozen=True)
class AlertChange:
    change_type: AlertChangeType
    alert_key: tuple[str, str, str, str]
    previous_alert: Optional[PortfolioAlert]
    current_alert: Optional[PortfolioAlert]
    message: str


@dataclass(frozen=True)
class PortfolioChangeReport:
    previous_evaluated_at: datetime
    current_evaluated_at: datetime
    change_count: int
    new_count: int
    worsened_count: int
    improved_count: int
    resolved_count: int
    changes: tuple[AlertChange, ...]

    def __post_init__(self) -> None:
        if self.previous_evaluated_at.tzinfo is None:
            raise ValueError(
                "previous_evaluated_at must be timezone-aware"
            )

        if self.current_evaluated_at.tzinfo is None:
            raise ValueError(
                "current_evaluated_at must be timezone-aware"
            )

        if self.current_evaluated_at <= self.previous_evaluated_at:
            raise ValueError(
                "current evaluation must be later than previous evaluation"
            )

        if self.change_count != len(self.changes):
            raise ValueError("change_count does not match changes")

        expected_counts = {
            AlertChangeType.NEW: self.new_count,
            AlertChangeType.WORSENED: self.worsened_count,
            AlertChangeType.IMPROVED: self.improved_count,
            AlertChangeType.RESOLVED: self.resolved_count,
        }

        for change_type, expected in expected_counts.items():
            actual = sum(
                change.change_type == change_type
                for change in self.changes
            )
            if expected != actual:
                raise ValueError(
                    f"{change_type.value} count does not match changes"
                )



class AlertLifecycleStatus(str, Enum):
    ACTIVE = "active"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


@dataclass(frozen=True)
class PortfolioAlertLifecycle:
    id: int
    alert_key: tuple[str, str, str, str]
    status: AlertLifecycleStatus
    first_seen_at: datetime
    last_seen_at: datetime
    acknowledged_at: Optional[datetime] = None
    acknowledged_by: Optional[str] = None
    resolved_at: Optional[datetime] = None

    def __post_init__(self) -> None:
        if self.id <= 0:
            raise ValueError("id must be positive")

        if len(self.alert_key) != 4:
            raise ValueError("alert_key must contain four components")

        timestamps = (
            self.first_seen_at,
            self.last_seen_at,
            self.acknowledged_at,
            self.resolved_at,
        )

        for timestamp in timestamps:
            if timestamp is not None and timestamp.tzinfo is None:
                raise ValueError("lifecycle timestamps must be timezone-aware")

        if self.last_seen_at < self.first_seen_at:
            raise ValueError("last_seen_at cannot precede first_seen_at")

        if (self.acknowledged_at is None) != (
            self.acknowledged_by is None
        ):
            raise ValueError(
                "acknowledged_at and acknowledged_by must be set together"
            )

        if self.acknowledged_by is not None:
            if not self.acknowledged_by.strip():
                raise ValueError("acknowledged_by cannot be empty")

        if self.status == AlertLifecycleStatus.RESOLVED:
            if self.resolved_at is None:
                raise ValueError("resolved lifecycle requires resolved_at")
        elif self.resolved_at is not None:
            raise ValueError(
                "unresolved lifecycle cannot have resolved_at"
            )

        if self.status == AlertLifecycleStatus.ACKNOWLEDGED:
            if self.acknowledged_at is None:
                raise ValueError(
                    "acknowledged lifecycle requires acknowledgment details"
                )
