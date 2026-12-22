"""Alert model definition for centralized incident management."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from sqlalchemy import JSON, DateTime, Enum as SqlEnum, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class AlertCategory(str, Enum):
    CHARGER_OFFLINE = "CHARGER_OFFLINE"
    CHARGER_OVERHEATING = "CHARGER_OVERHEATING"
    LOW_VOLTAGE = "LOW_VOLTAGE"
    OVERCURRENT = "OVERCURRENT"
    COMMUNICATION_FAILURE = "COMMUNICATION_FAILURE"
    POWER_FLUCTUATION = "POWER_FLUCTUATION"
    CRITICAL_FAULT = "CRITICAL_FAULT"
    RECOVERY_FAILED = "RECOVERY_FAILED"
    RECOVERY_SUCCESS = "RECOVERY_SUCCESS"
    SYSTEM_WARNING = "SYSTEM_WARNING"


class AlertSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class AlertStatus(str, Enum):
    ACTIVE = "ACTIVE"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"


class Alert(Base):
    __tablename__ = "alerts"

    __table_args__ = (
        Index("ix_alerts_charger_created", "charger_id", "created_at"),
        Index("ix_alerts_fault", "fault_id"),
        Index("ix_alerts_recovery_action", "recovery_action_id"),
        Index("ix_alerts_status", "status"),
        Index("ix_alerts_severity", "severity"),
        Index("ix_alerts_category", "category"),
        Index("ix_alerts_status_category", "status", "category"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[int | None] = mapped_column(ForeignKey("chargers.id", ondelete="SET NULL"), nullable=True)
    fault_id: Mapped[int | None] = mapped_column(ForeignKey("faults.id", ondelete="SET NULL"), nullable=True)
    recovery_action_id: Mapped[int | None] = mapped_column(
        ForeignKey("recovery_actions.id", ondelete="SET NULL"),
        nullable=True,
    )
    category: Mapped[AlertCategory] = mapped_column(SqlEnum(AlertCategory, name="alert_category_enum"), nullable=False)
    severity: Mapped[AlertSeverity] = mapped_column(SqlEnum(AlertSeverity, name="alert_severity_enum"), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[AlertStatus] = mapped_column(
        SqlEnum(AlertStatus, name="alert_status_enum"),
        nullable=False,
        default=AlertStatus.ACTIVE,
        server_default=AlertStatus.ACTIVE.value,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    dedup_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    alert_metadata: Mapped[dict | None] = mapped_column("metadata", JSON, nullable=True)

    charger = relationship("Charger", back_populates="alerts")
    fault = relationship("Fault", back_populates="alerts")
    recovery_action = relationship("RecoveryAction", back_populates="alerts")
    notifications = relationship("Notification", back_populates="alert", cascade="all, delete-orphan")
