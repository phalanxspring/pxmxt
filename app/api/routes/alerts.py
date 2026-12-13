from __future__ import annotations

from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.api.dependencies import get_db_session
from app.database.repositories.observations import HistoricalObservationError
from app.database.services.lifecycle import (
    ObservedEpisode,
    get_observed_alert,
    get_observed_alert_history,
    list_observed_alerts_page,
)
from app.monitoring.completeness import EvaluationState
from app.monitoring.models import (
    AlertCategory,
    AlertLifecycleStatus,
)
from app.schemas.alerts import (
    AlertListResponse,
    AlertObservationResponse,
    AlertResponse,
)


router = APIRouter(
    prefix="/api/v1/alerts",
    tags=["alerts"],
    responses={
        401: {"description": "Authentication required"},
        503: {"description": "Authentication unavailable"},
        500: {"description": "Observation integrity failure"},
    },
    dependencies=[Depends(get_current_user)],
)


@contextmanager
def _observation_errors():
    try:
        yield
    except HistoricalObservationError as exc:
        raise HTTPException(
            status_code=500,
            detail="Alert lifecycle has missing or ambiguous observation data",
        ) from exc


def _present_observation(episode: ObservedEpisode) -> AlertObservationResponse:
    lifecycle, source = episode
    evidence = source.evidence
    if evidence is None:
        raise HTTPException(status_code=500, detail="Missing monitoring context")

    verified = evidence.source_state is EvaluationState.EVALUATED
    latest = source.snapshot_id == evidence.latest_snapshot_id
    # Expiration monitoring is independent of portfolio financial availability.
    # An evaluated unavailability diagnostic cannot verify a financial value.
    available = (
        source.alert.category is AlertCategory.EXPIRATION
        or evidence.financial_evaluation_available is True
    )
    return AlertObservationResponse(
        observed_at=source.evaluated_at,
        source_state=evidence.source_state,
        last_verified_at=source.evaluated_at if verified else None,
        latest_cycle_at=evidence.latest_cycle_at,
        latest_state=evidence.latest_state,
        latest_condition_cleared=evidence.latest_condition_cleared,
        resolution_confirmed=evidence.resolution_confirmed,
        financial_evaluation_available=evidence.financial_evaluation_available,
        is_latest_cycle=latest,
        is_current_verified=(
            latest and verified and available and lifecycle.resolved_at is None
        ),
    )


def _present_alert(episode: ObservedEpisode) -> AlertResponse:
    lifecycle, observation = episode
    alert = observation.alert
    return AlertResponse(
        lifecycle_id=lifecycle.id,
        category=alert.category,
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
        observation=_present_observation(episode),
    )


@router.get("", response_model=AlertListResponse)
def get_alerts(
    status: AlertLifecycleStatus | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=2**63 - 1),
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

    with _observation_errors():
        episodes, total = list_observed_alerts_page(session, status, limit, offset)

    return AlertListResponse(
        items=[_present_alert(item) for item in episodes],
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
    limit: int | None = Query(default=None, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=2**63 - 1),
    session: Session = Depends(get_db_session),
) -> list[AlertResponse]:
    """Retrieve episodes oldest first. Omit limit for legacy full history."""

    for name, value in (
        ("metric", metric),
        ("underlying_symbol", underlying_symbol),
        ("position_id", position_id),
    ):
        if value and not value.strip():
            raise HTTPException(status_code=422, detail=f"{name} cannot be empty")

    alert_key = (category.value, metric, underlying_symbol, position_id)
    with _observation_errors():
        episodes = get_observed_alert_history(session, alert_key, limit=limit, offset=offset)
    return [_present_alert(item) for item in episodes]


@router.get(
    "/{lifecycle_id:int}", response_model=AlertResponse,
    responses={404: {"description": "Alert lifecycle not found"}},
)
def get_alert(
    lifecycle_id: int = Path(le=2**63 - 1),
    session: Session = Depends(get_db_session),
) -> AlertResponse:
    """Retrieve one alert lifecycle episode."""

    with _observation_errors():
        episode = get_observed_alert(session, lifecycle_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="Alert lifecycle not found")
    return _present_alert(episode)
