
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import PortfolioAlertLifecycleRecord
from app.monitoring.change_detection import _alert_key
from app.monitoring.models import (
    AlertLifecycleStatus,
    PortfolioAlertLifecycle,
    PortfolioMonitoringResult,
)


def _to_domain(
    record: PortfolioAlertLifecycleRecord,
) -> PortfolioAlertLifecycle:
    return PortfolioAlertLifecycle(
        id=record.id,
        alert_key=(
            record.category,
            record.metric,
            record.underlying_symbol,
            record.position_id,
        ),
        status=AlertLifecycleStatus(record.status),
        first_seen_at=record.first_seen_at,
        last_seen_at=record.last_seen_at,
        acknowledged_at=record.acknowledged_at,
        acknowledged_by=record.acknowledged_by,
        resolved_at=record.resolved_at,
    )


def sync_alert_lifecycle(
    session: Session,
    result: PortfolioMonitoringResult,
) -> int:
    """
    Synchronize open alert lifecycle episodes with a monitoring result.

    The caller owns transaction commit and rollback.

    Returns the number of lifecycle records inserted or updated.
    """
    if not isinstance(result, PortfolioMonitoringResult):
        raise TypeError(
            "result must be a PortfolioMonitoringResult"
        )

    current_alerts = {}

    for alert in result.alerts:
        key = _alert_key(alert)

        if key in current_alerts:
            raise ValueError(
                f"duplicate alert identity in current monitoring result: {key}"
            )

        current_alerts[key] = alert

    statement = select(
        PortfolioAlertLifecycleRecord
    ).where(
        PortfolioAlertLifecycleRecord.resolved_at.is_(None)
    )

    open_records = session.execute(statement).scalars().all()

    open_by_key = {
        (
            record.category,
            record.metric,
            record.underlying_symbol,
            record.position_id,
        ): record
        for record in open_records
    }

    changed_count = 0

    for key in current_alerts:
        record = open_by_key.get(key)

        if record is None:
            session.add(
                PortfolioAlertLifecycleRecord(
                    category=key[0],
                    metric=key[1],
                    underlying_symbol=key[2],
                    position_id=key[3],
                    status=AlertLifecycleStatus.ACTIVE.value,
                    first_seen_at=result.evaluated_at,
                    last_seen_at=result.evaluated_at,
                )
            )
            changed_count += 1
            continue

        if record.last_seen_at != result.evaluated_at:
            record.last_seen_at = result.evaluated_at
            changed_count += 1

    for key, record in open_by_key.items():
        if key not in current_alerts:
            record.status = AlertLifecycleStatus.RESOLVED.value
            record.resolved_at = result.evaluated_at
            changed_count += 1

    session.flush()

    return changed_count


def get_alert_lifecycle(
    session: Session,
    lifecycle_id: int,
) -> PortfolioAlertLifecycle | None:
    """Retrieve one lifecycle episode by ID."""
    if isinstance(lifecycle_id, bool) or not isinstance(lifecycle_id, int):
        raise TypeError("lifecycle_id must be an integer")

    record = session.get(
        PortfolioAlertLifecycleRecord,
        lifecycle_id,
    )

    if record is None:
        return None

    return _to_domain(record)


def get_alert_lifecycle_history(
    session: Session,
    alert_key: tuple[str, str, str, str],
) -> list[PortfolioAlertLifecycle]:
    """Retrieve all lifecycle episodes for one stable alert identity."""
    if not isinstance(alert_key, tuple) or len(alert_key) != 4:
        raise ValueError(
            "alert_key must be a tuple containing four components"
        )

    statement = (
        select(PortfolioAlertLifecycleRecord)
        .where(
            PortfolioAlertLifecycleRecord.category == alert_key[0],
            PortfolioAlertLifecycleRecord.metric == alert_key[1],
            PortfolioAlertLifecycleRecord.underlying_symbol == alert_key[2],
            PortfolioAlertLifecycleRecord.position_id == alert_key[3],
        )
        .order_by(
            PortfolioAlertLifecycleRecord.first_seen_at,
            PortfolioAlertLifecycleRecord.id,
        )
    )

    records = session.execute(statement).scalars().all()

    return [_to_domain(record) for record in records]


def acknowledge_alert(
    session: Session,
    lifecycle_id: int,
    username: str,
    acknowledged_at: datetime | None = None,
) -> PortfolioAlertLifecycle:
    """
    Acknowledge an active alert episode.

    The first acknowledgment is retained. Repeated acknowledgment
    returns the existing record without replacing its original user
    or timestamp.

    The caller owns transaction commit and rollback.
    """
    if isinstance(lifecycle_id, bool) or not isinstance(lifecycle_id, int):
        raise TypeError("lifecycle_id must be an integer")

    if lifecycle_id <= 0:
        raise ValueError("lifecycle_id must be positive")

    if not isinstance(username, str) or not username.strip():
        raise ValueError("username cannot be empty")

    username = username.strip()

    if len(username) > 128:
        raise ValueError("username cannot exceed 128 characters")

    if acknowledged_at is None:
        acknowledged_at = datetime.now(timezone.utc)

    if (
        acknowledged_at.tzinfo is None
        or acknowledged_at.utcoffset() is None
    ):
        raise ValueError("acknowledged_at must be timezone-aware")

    record = session.get(
        PortfolioAlertLifecycleRecord,
        lifecycle_id,
    )

    if record is None:
        raise ValueError("alert lifecycle record not found")

    if record.status == AlertLifecycleStatus.RESOLVED.value:
        raise ValueError("cannot acknowledge a resolved alert")

    if record.status == AlertLifecycleStatus.ACKNOWLEDGED.value:
        return _to_domain(record)

    if record.status != AlertLifecycleStatus.ACTIVE.value:
        raise ValueError("alert lifecycle has an invalid status")

    if acknowledged_at < record.first_seen_at:
        raise ValueError(
            "acknowledged_at cannot precede first_seen_at"
        )

    record.status = AlertLifecycleStatus.ACKNOWLEDGED.value
    record.acknowledged_at = acknowledged_at
    record.acknowledged_by = username

    session.flush()

    return _to_domain(record)


def list_open_alert_lifecycles(
    session: Session,
    status: AlertLifecycleStatus | None = None,
) -> list[PortfolioAlertLifecycle]:
    """Retrieve unresolved lifecycle episodes, optionally by status."""
    if status is not None and not isinstance(
        status, AlertLifecycleStatus
    ):
        raise TypeError("status must be an AlertLifecycleStatus or None")

    statement = select(
        PortfolioAlertLifecycleRecord
    ).where(
        PortfolioAlertLifecycleRecord.resolved_at.is_(None)
    )

    if status is not None:
        statement = statement.where(
            PortfolioAlertLifecycleRecord.status == status.value
        )

    statement = statement.order_by(
        PortfolioAlertLifecycleRecord.last_seen_at.desc(),
        PortfolioAlertLifecycleRecord.id.desc(),
    )

    records = session.execute(statement).scalars().all()

    return [_to_domain(record) for record in records]


def list_open_alert_lifecycles_page(
    session: Session,
    status: AlertLifecycleStatus | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[PortfolioAlertLifecycle], int]:
    """
    Retrieve one page of unresolved lifecycle episodes and total count.

    The total count applies to the complete filtered result, not
    just the returned page.
    """
    if status is not None and not isinstance(
        status, AlertLifecycleStatus
    ):
        raise TypeError("status must be an AlertLifecycleStatus or None")

    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer")

    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("offset must be a non-negative integer")

    filters = [
        PortfolioAlertLifecycleRecord.resolved_at.is_(None)
    ]

    if status is not None:
        filters.append(
            PortfolioAlertLifecycleRecord.status == status.value
        )

    total = session.execute(
        select(func.count())
        .select_from(PortfolioAlertLifecycleRecord)
        .where(*filters)
    ).scalar_one()

    statement = (
        select(PortfolioAlertLifecycleRecord)
        .where(*filters)
        .order_by(
            PortfolioAlertLifecycleRecord.last_seen_at.desc(),
            PortfolioAlertLifecycleRecord.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    )

    records = session.execute(statement).scalars().all()

    return [_to_domain(record) for record in records], total
