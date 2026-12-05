from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_db_session
from app.database.models import (
    MonitoringSnapshotRecord,
    PortfolioAlertRecord,
)
from app.database.services.lifecycle import (
    get_alert_lifecycle_details,
    get_alert_lifecycle_history_for_key,
    list_open_alerts,
)
from app.monitoring.models import (
    AlertCategory,
    AlertLifecycleStatus,
)
from app.schemas.alerts import (
    AlertListResponse,
    AlertResponse,
)


router = APIRouter(
    prefix="/api/v1/alerts",
    tags=["alerts"],
)


def _alert_record_for_lifecycle(
    session: Session,
    lifecycle,
) -> PortfolioAlertRecord | None:
    """Find the alert from the snapshot matching the lifecycle's last sighting."""

    category, metric, underlying_symbol, position_id = (
        lifecycle.alert_key
    )

    statement = (
        select(PortfolioAlertRecord)
        .join(
            MonitoringSnapshotRecord,
            PortfolioAlertRecord.snapshot_id
            == MonitoringSnapshotRecord.id,
        )
        .where(
            MonitoringSnapshotRecord.evaluated_at
            == lifecycle.last_seen_at,
            PortfolioAlertRecord.category == category,
            PortfolioAlertRecord.metric == metric,
            PortfolioAlertRecord.underlying_symbol
            == (underlying_symbol or None),
            PortfolioAlertRecord.position_id
            == (position_id or None),
        )
        .order_by(PortfolioAlertRecord.id.desc())
        .limit(1)
    )

    return session.execute(statement).scalar_one_or_none()


def _present_alert(
    lifecycle,
    alert: PortfolioAlertRecord | None,
) -> AlertResponse:
    """Combine persisted alert data with its lifecycle state."""

    if alert is None:
        raise HTTPException(
            status_code=500,
            detail=(
                "Alert lifecycle data has no matching monitoring "
                "snapshot record"
            ),
        )

    return AlertResponse(
        lifecycle_id=lifecycle.id,
        category=AlertCategory(alert.category),
        metric=alert.metric,
        underlying_symbol=alert.underlying_symbol,
        position_id=alert.position_id,
        severity=alert.severity,
        message=alert.message,
        observed_value=alert.observed_value,
        threshold_value=alert.threshold_value,
        alert_created_at=alert.created_at,
        status=lifecycle.status,
        first_seen_at=lifecycle.first_seen_at,
        last_seen_at=lifecycle.last_seen_at,
        acknowledged_at=lifecycle.acknowledged_at,
        acknowledged_by=lifecycle.acknowledged_by,
        resolved_at=lifecycle.resolved_at,
    )


@router.get("", response_model=AlertListResponse)
def get_alerts(
    status: AlertLifecycleStatus | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db_session),
) -> AlertListResponse:
    """List open alerts, optionally filtered by lifecycle status."""

    if status == AlertLifecycleStatus.RESOLVED:
        raise HTTPException(
            status_code=422,
            detail="The alerts list only supports active or acknowledged status",
        )

    lifecycles = list_open_alerts(
        session,
        status=status,
    )

    total = len(lifecycles)
    page = lifecycles[offset : offset + limit]

    with session.begin():
        items = [
            _present_alert(
                lifecycle,
                _alert_record_for_lifecycle(session, lifecycle),
            )
            for lifecycle in page
        ]

    return AlertListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/history", response_model=list[AlertResponse])
def get_alert_history(
    category: AlertCategory,
    metric: str = Query(min_length=1, max_length=128),
    underlying_symbol: str = Query(default="", max_length=32),
    position_id: str = Query(default="", max_length=128),
    session: Session = Depends(get_db_session),
) -> list[AlertResponse]:
    """Retrieve all lifecycle episodes for one stable alert identity."""

    alert_key = (
        category.value,
        metric.strip(),
        underlying_symbol.strip(),
        position_id.strip(),
    )

    if not alert_key[1]:
        raise HTTPException(
            status_code=422,
            detail="metric cannot be empty",
        )

    lifecycles = get_alert_lifecycle_history_for_key(
        session,
        alert_key,
    )

    with session.begin():
        return [
            _present_alert(
                lifecycle,
                _alert_record_for_lifecycle(session, lifecycle),
            )
            for lifecycle in lifecycles
        ]


@router.get("/{lifecycle_id:int}", response_model=AlertResponse)
def get_alert(
    lifecycle_id: int,
    session: Session = Depends(get_db_session),
) -> AlertResponse:
    """Retrieve one alert lifecycle episode."""

    lifecycle = get_alert_lifecycle_details(
        session,
        lifecycle_id,
    )

    if lifecycle is None:
        raise HTTPException(
            status_code=404,
            detail="Alert lifecycle not found",
        )

    with session.begin():
        alert = _alert_record_for_lifecycle(
            session,
            lifecycle,
        )

    return _present_alert(lifecycle, alert)
