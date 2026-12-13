from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict

from app.monitoring.completeness import EvaluationState
from app.monitoring.models import (
    AlertCategory,
    AlertLifecycleStatus,
    AlertSeverity,
)
from app.monitoring.time import normalize_utc_timestamp


# Normalize after parsing so aware ISO strings and datetime objects agree.
AlertTimestamp = Annotated[datetime, AfterValidator(normalize_utc_timestamp)]


class AlertObservationResponse(BaseModel):
    """Evidence for the displayed value and the newest persisted cycle.

    A null state denotes legacy monitoring. Financial availability is null
    without an evaluated portfolio availability check. Current means verified
    in the latest persisted cycle, with no wall-clock freshness guarantee.
    """

    model_config = ConfigDict(frozen=True)

    observed_at: AlertTimestamp
    source_state: EvaluationState | None
    last_verified_at: AlertTimestamp | None
    latest_cycle_at: AlertTimestamp
    latest_state: EvaluationState | None
    latest_condition_cleared: bool
    resolution_confirmed: bool
    financial_evaluation_available: bool | None
    is_latest_cycle: bool
    is_current_verified: bool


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
    alert_created_at: AlertTimestamp

    status: AlertLifecycleStatus
    first_seen_at: AlertTimestamp
    last_seen_at: AlertTimestamp
    acknowledged_at: AlertTimestamp | None
    acknowledged_by: str | None
    resolved_at: AlertTimestamp | None
    observation: AlertObservationResponse | None = None


class AlertListResponse(BaseModel):
    """Paginated list of alert lifecycle episodes."""

    model_config = ConfigDict(frozen=True)

    items: list[AlertResponse]
    total: int
    limit: int
    offset: int
