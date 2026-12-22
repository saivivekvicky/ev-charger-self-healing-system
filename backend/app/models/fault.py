"""Fault model definition."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from sqlalchemy import JSON, DateTime, Enum as SqlEnum, Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class FaultSeverity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class FaultStatus(str, Enum):
    OPEN = "OPEN"
    INVESTIGATING = "INVESTIGATING"
    RESOLVED = "RESOLVED"
    ESCALATED = "ESCALATED"


class Fault(Base):
    __tablename__ = "faults"

    __table_args__ = (
        Index("ix_faults_charger_detected", "charger_id", "detected_at"),
        Index("ix_faults_status", "status"),
        Index("ix_faults_severity", "severity"),
        Index("ix_faults_type_detected", "fault_type", "detected_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[int] = mapped_column(ForeignKey("chargers.id", ondelete="CASCADE"), nullable=False)
    fault_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    fault_type: Mapped[str] = mapped_column(String(100), nullable=False)
    severity: Mapped[FaultSeverity] = mapped_column(SqlEnum(FaultSeverity, name="fault_severity_enum"), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[FaultStatus] = mapped_column(
        SqlEnum(FaultStatus, name="fault_status_enum"),
        nullable=False,
        default=FaultStatus.OPEN,
    )
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    affected_parameters: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    diagnostic_details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    detection_source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    normal_readings_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default='0')

    charger = relationship("Charger", back_populates="faults")
    recovery_actions = relationship("RecoveryAction", back_populates="fault", cascade="all, delete-orphan")
    alerts = relationship("Alert", back_populates="fault")
