from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.monitoring.models import (
    AlertCategory,
    AlertLifecycleStatus,
    AlertSeverity,
)


class AlertResponse(BaseModel):
    """Alert details combined with its lifecycle episode."""

    model_config = ConfigDict(frozen=True)

    lifecycle_id: int
    category: AlertCategory
    metric: str
    underlying_symbol: str | None
    position_id: str | None

    severity: AlertSeverity
    message: str
    observed_value: float | None
    threshold_value: float | None
    alert_created_at: datetime

    status: AlertLifecycleStatus
    first_seen_at: datetime
    last_seen_at: datetime
    acknowledged_at: datetime | None
    acknowledged_by: str | None
    resolved_at: datetime | None


class AlertListResponse(BaseModel):
    """Paginated list of alert lifecycle episodes."""

    model_config = ConfigDict(frozen=True)

    items: list[AlertResponse]
    total: int
    limit: int
    offset: int
