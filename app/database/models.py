
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.database.types import UTCDateTime


class MonitoringSnapshotRecord(Base):
    """Persisted portfolio monitoring evaluation."""

    __tablename__ = "monitoring_snapshots"

    __table_args__ = (
        CheckConstraint("alert_count >= 0"),
        CheckConstraint("critical_count >= 0"),
        CheckConstraint("warning_count >= 0"),
        CheckConstraint("info_count >= 0"),
        CheckConstraint(
            "alert_count = critical_count + warning_count + info_count"
        ),
        Index(
            "ix_monitoring_snapshots_evaluated_at",
            "evaluated_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    evaluated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
    )

    alert_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    critical_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    warning_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    info_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    alerts: Mapped[list["PortfolioAlertRecord"]] = relationship(
        back_populates="snapshot",
        cascade="all, delete-orphan",
        order_by="PortfolioAlertRecord.id",
    )


class PortfolioAlertRecord(Base):
    """An individual alert belonging to a monitoring snapshot."""

    __tablename__ = "portfolio_alerts"

    __table_args__ = (
        UniqueConstraint(
            "snapshot_id",
            "alert_id",
            name="uq_portfolio_alert_snapshot_alert",
        ),
        Index(
            "ix_portfolio_alerts_snapshot_id",
            "snapshot_id",
        ),
        Index(
            "ix_portfolio_alerts_metric",
            "metric",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    snapshot_id: Mapped[int] = mapped_column(
        ForeignKey(
            "monitoring_snapshots.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    alert_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    category: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    severity: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )

    metric: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
    )

    message: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    observed_value: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    threshold_value: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    underlying_symbol: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
    )

    position_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
    )

    snapshot: Mapped["MonitoringSnapshotRecord"] = relationship(
        back_populates="alerts",
    )


class PortfolioAlertChangeRecord(Base):
    """A detected change between two monitoring snapshots."""

    __tablename__ = "portfolio_alert_changes"

    __table_args__ = (
        UniqueConstraint(
            "previous_snapshot_id",
            "current_snapshot_id",
            "alert_key",
            name="uq_portfolio_alert_change",
        ),
        CheckConstraint(
            "previous_snapshot_id != current_snapshot_id"
        ),
        Index(
            "ix_portfolio_alert_changes_current",
            "current_snapshot_id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    previous_snapshot_id: Mapped[int] = mapped_column(
        ForeignKey(
            "monitoring_snapshots.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    current_snapshot_id: Mapped[int] = mapped_column(
        ForeignKey(
            "monitoring_snapshots.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    change_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )

    alert_key: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
    )

    message: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )


class PortfolioAlertLifecycleRecord(Base):
    """Track the acknowledgment and resolution history of an alert episode."""

    __tablename__ = "portfolio_alert_lifecycle"

    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'acknowledged', 'resolved')",
            name="ck_portfolio_alert_lifecycle_status",
        ),
        CheckConstraint(
            "(acknowledged_at IS NULL) = (acknowledged_by IS NULL)",
            name="ck_portfolio_alert_lifecycle_acknowledgment",
        ),
        CheckConstraint(
            "(status = 'resolved' AND resolved_at IS NOT NULL) OR "
            "(status IN ('active', 'acknowledged') AND resolved_at IS NULL)",
            name="ck_portfolio_alert_lifecycle_resolution",
        ),
        Index(
            "uq_portfolio_alert_lifecycle_open_identity",
            "category",
            "metric",
            "underlying_symbol",
            "position_id",
            unique=True,
            sqlite_where=text("resolved_at IS NULL"),
            postgresql_where=text("resolved_at IS NULL"),
        ),
        Index(
            "ix_portfolio_alert_lifecycle_status_last_seen",
            "status",
            "last_seen_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    category: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    metric: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
    )

    underlying_symbol: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="",
    )

    position_id: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        default="",
    )

    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="active",
    )

    first_seen_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
    )

    last_seen_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        nullable=False,
    )

    acknowledged_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(),
        nullable=True,
    )

    acknowledged_by: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )

    resolved_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(),
        nullable=True,
    )
