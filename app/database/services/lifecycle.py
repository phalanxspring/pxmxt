
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.database.repositories.lifecycle import (
    acknowledge_alert,
    get_alert_lifecycle,
    get_alert_lifecycle_history,
    list_open_alert_lifecycles,
    list_open_alert_lifecycles_page,
)
from app.monitoring.models import (
    AlertLifecycleStatus,
    PortfolioAlertLifecycle,
)


def _require_clean_session(session: Session) -> None:
    """Require the service to own the session transaction."""
    if session.in_transaction():
        raise RuntimeError(
            "lifecycle services require a session "
            "without an active transaction"
        )


def list_open_alerts(
    session: Session,
    status: AlertLifecycleStatus | None = None,
) -> list[PortfolioAlertLifecycle]:
    """
    List unresolved alert episodes.

    Results include active and acknowledged alerts by default.
    Optionally filter by lifecycle status.
    """
    if status == AlertLifecycleStatus.RESOLVED:
        raise ValueError(
            "list_open_alerts only supports active or acknowledged alerts"
        )

    _require_clean_session(session)

    with session.begin():
        return list_open_alert_lifecycles(
            session,
            status=status,
        )


def list_open_alerts_page(
    session: Session,
    status: AlertLifecycleStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[PortfolioAlertLifecycle], int]:
    """
    List one page of unresolved alerts and the total matching count.

    Pagination is performed by the database rather than in memory.
    """
    if status == AlertLifecycleStatus.RESOLVED:
        raise ValueError(
            "list_open_alerts_page only supports active or acknowledged alerts"
        )

    _require_clean_session(session)

    with session.begin():
        return list_open_alert_lifecycles_page(
            session,
            status=status,
            limit=limit,
            offset=offset,
        )


def get_alert_lifecycle_details(
    session: Session,
    lifecycle_id: int,
) -> PortfolioAlertLifecycle | None:
    """Retrieve one lifecycle episode by its database ID."""
    _require_clean_session(session)

    with session.begin():
        return get_alert_lifecycle(
            session,
            lifecycle_id,
        )


def get_alert_lifecycle_history_for_key(
    session: Session,
    alert_key: tuple[str, str, str, str],
) -> list[PortfolioAlertLifecycle]:
    """Retrieve all historical episodes for one alert identity."""
    _require_clean_session(session)

    with session.begin():
        return get_alert_lifecycle_history(
            session,
            alert_key,
        )


def acknowledge_portfolio_alert(
    session: Session,
    lifecycle_id: int,
    username: str,
    acknowledged_at: datetime | None = None,
) -> PortfolioAlertLifecycle:
    """
    Acknowledge an alert episode transactionally.

    Repeated acknowledgments preserve the original user and timestamp.
    """
    _require_clean_session(session)

    with session.begin():
        return acknowledge_alert(
            session,
            lifecycle_id,
            username,
            acknowledged_at,
        )
