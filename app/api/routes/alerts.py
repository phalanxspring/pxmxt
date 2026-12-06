from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.api.dependencies import get_db_session
from app.database.models import (
    MonitoringSnapshotRecord,
    PortfolioAlertRecord,
)
from app.database.services.lifecycle import (
    get_alert_lifecycle_details,
    get_alert_lifecycle_history_for_key,
    list_open_alerts_page,
)
from app.monitoring.models import (
    AlertCategory,
    AlertLifecycleStatus,
    PortfolioAlertLifecycle,
)
from app.schemas.alerts import (
    AlertListResponse,
    AlertResponse,
)


router = APIRouter(
    prefix="/api/v1/alerts",
    tags=["alerts"],
    dependencies=[Depends(get_current_user)],
)


def _alert_records_for_lifecycles(
    session: Session,
    lifecycles: list[PortfolioAlertLifecycle],
) -> dict[int, PortfolioAlertRecord]:
    """
    Retrieve matching snapshot alert records for multiple lifecycles.

    Uses one query for the entire collection rather than issuing
    one query per lifecycle.

    If multiple snapshot records match the same lifecycle identity
    and timestamp, the record with the highest ID is selected.
    """
    if not lifecycles:
        return {}

    conditions = []

    for lifecycle in lifecycles:
        category, metric, underlying_symbol, position_id = (
            lifecycle.alert_key
        )

        conditions.append(
            and_(
                MonitoringSnapshotRecord.evaluated_at
                == lifecycle.last_seen_at,
                PortfolioAlertRecord.category == category,
                PortfolioAlertRecord.metric == metric,
                PortfolioAlertRecord.underlying_symbol
                == (underlying_symbol or None),
                PortfolioAlertRecord.position_id
                == (position_id or None),
            )
        )

    statement = (
        select(
            PortfolioAlertRecord,
            MonitoringSnapshotRecord.evaluated_at,
        )
        .join(
            MonitoringSnapshotRecord,
            PortfolioAlertRecord.snapshot_id
            == MonitoringSnapshotRecord.id,
        )
        .where(or_(*conditions))
        .order_by(PortfolioAlertRecord.id.desc())
    )

    rows = session.execute(statement).all()

    alerts_by_key = {}

    for alert, evaluated_at in rows:
        key = (
            evaluated_at,
            alert.category,
            alert.metric,
            alert.underlying_symbol or "",
            alert.position_id or "",
        )

        # Results are ordered by descending alert ID, so the first
        # matching record is the newest one for this identity.
        alerts_by_key.setdefault(key, alert)

    return {
        lifecycle.id: alerts_by_key.get(
            (
                lifecycle.last_seen_at,
                lifecycle.alert_key[0],
                lifecycle.alert_key[1],
                lifecycle.alert_key[2],
                lifecycle.alert_key[3],
            )
        )
        for lifecycle in lifecycles
    }


def _present_alert(
    lifecycle: PortfolioAlertLifecycle,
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
            detail=(
                "The alerts list only supports active or "
                "acknowledged status"
            ),
        )

    lifecycles, total = list_open_alerts_page(
        session,
        status=status,
        limit=limit,
        offset=offset,
    )

    with session.begin():
        alert_records = _alert_records_for_lifecycles(
            session,
            lifecycles,
        )

        items = [
            _present_alert(
                lifecycle,
                alert_records.get(lifecycle.id),
            )
            for lifecycle in lifecycles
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
        alert_records = _alert_records_for_lifecycles(
            session,
            lifecycles,
        )

        return [
            _present_alert(
                lifecycle,
                alert_records.get(lifecycle.id),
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
        alert_records = _alert_records_for_lifecycles(
            session,
            [lifecycle],
        )

    return _present_alert(
        lifecycle,
        alert_records.get(lifecycle.id),
    )
