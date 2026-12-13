
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.database.models import (
    MonitoringSnapshotRecord,
    PortfolioAlertLifecycleRecord,
)
from app.monitoring.change_detection import _alert_key
from sqlalchemy import tuple_
from app.monitoring.time import normalize_utc_timestamp
from app.monitoring.models import (
    AlertCategory,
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

    Completeness-aware histories require exact evaluation evidence
    before refreshing an existing observation, and explicit clearance
    before resolving an absent alert. Expiration alerts always require
    explicit evidence.

    Returns the number of lifecycle records inserted or updated.
    """
    if not isinstance(result, PortfolioMonitoringResult):
        raise TypeError(
            "result must be a PortfolioMonitoringResult"
        )

    timestamp = normalize_utc_timestamp(
        result.evaluated_at,
        field_name="evaluated_at",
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

    completeness = result.completeness

    # Once completeness-aware monitoring has been persisted,
    # a later legacy snapshot must not restore implicit clearance.
    completeness_aware = completeness is not None

    if not completeness_aware and open_records:
        completeness_aware = bool(
            session.scalar(
                select(
                    exists().where(
                        MonitoringSnapshotRecord.has_completeness.is_(True)
                    )
                )
            )
        )

    def requires_explicit_evidence(key):
        return (
            completeness_aware
            or key[0] == AlertCategory.EXPIRATION.value
        )

    def observation_authorized(key):
        if not requires_explicit_evidence(key):
            return True

        return (
            completeness is not None
            and completeness.was_evaluated(key)
        )

    def resolution_authorized(key):
        if not requires_explicit_evidence(key):
            return True

        return (
            completeness is not None
            and completeness.can_resolve(key)
        )

    # Validate all proposed mutations before changing any
    # lifecycle record. Incomplete observations do not acquire
    # authority to refresh or resolve an existing episode.
    for key, record in open_by_key.items():
        if key in current_alerts:
            if (
                observation_authorized(key)
                and timestamp < record.last_seen_at
            ):
                raise ValueError(
                    "Observation timestamp cannot precede "
                    "last_seen_at."
                )

        elif resolution_authorized(key):
            if timestamp < record.last_seen_at:
                raise ValueError(
                    "Resolution timestamp cannot precede "
                    "last_seen_at."
                )

            if (
                record.acknowledged_at is not None
                and timestamp < record.acknowledged_at
            ):
                raise ValueError(
                    "Resolution timestamp cannot precede "
                    "acknowledged_at."
                )

    # A new episode cannot overlap a previously resolved
    # episode with the same exact alert identity.
    new_keys = sorted(
        current_alerts.keys() - open_by_key.keys()
    )

    if new_keys:
        identity_columns = (
            PortfolioAlertLifecycleRecord.category,
            PortfolioAlertLifecycleRecord.metric,
            PortfolioAlertLifecycleRecord.underlying_symbol,
            PortfolioAlertLifecycleRecord.position_id,
        )

        # Four bound values per identity. Keep each batch
        # below the traditional SQLite 999-variable limit.
        batch_size = 200

        for start in range(0, len(new_keys), batch_size):
            batch = new_keys[start:start + batch_size]

            resolved_statement = (
                select(
                    *identity_columns,
                    func.max(
                        PortfolioAlertLifecycleRecord.resolved_at
                    ),
                )
                .where(
                    PortfolioAlertLifecycleRecord.resolved_at.is_not(None),
                    tuple_(*identity_columns).in_(batch),
                )
                .group_by(*identity_columns)
            )

            for _, _, _, _, resolved_at in session.execute(
                resolved_statement
            ):
                resolved_at = normalize_utc_timestamp(
                    resolved_at,
                    field_name="previous resolved_at",
                )

                if timestamp <= resolved_at:
                    raise ValueError(
                        "New lifecycle episode must follow "
                        "the previous resolution."
                    )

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
                    first_seen_at=timestamp,
                    last_seen_at=timestamp,
                )
            )
            changed_count += 1
            continue

        if (
            observation_authorized(key)
            and record.last_seen_at < timestamp
        ):
            record.last_seen_at = timestamp
            changed_count += 1

    for key, record in open_by_key.items():
        if (
            key not in current_alerts
            and resolution_authorized(key)
        ):
            record.status = AlertLifecycleStatus.RESOLVED.value
            record.resolved_at = timestamp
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
    *,
    limit: int | None = None,
    offset: int = 0,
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
        .limit(limit)
        .offset(offset)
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

    acknowledged_at = normalize_utc_timestamp(
        acknowledged_at,
        field_name="acknowledged_at",
    )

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
