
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

