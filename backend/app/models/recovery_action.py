"""Recovery action model definition."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from sqlalchemy import Boolean, DateTime, Enum as SqlEnum, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class RecoveryStatus(str, Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class RecoveryAction(Base):
    __tablename__ = "recovery_actions"

    __table_args__ = (
        Index("ix_recovery_actions_charger_started", "charger_id", "started_at"),
        Index("ix_recovery_actions_fault", "fault_id"),
        Index("ix_recovery_actions_status", "status"),
        Index("ix_recovery_actions_started_at", "started_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[int] = mapped_column(ForeignKey("chargers.id", ondelete="CASCADE"), nullable=False)
    fault_id: Mapped[int] = mapped_column(ForeignKey("faults.id", ondelete="CASCADE"), nullable=False)
    action_type: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=3, server_default="3")
    status: Mapped[RecoveryStatus] = mapped_column(
        SqlEnum(RecoveryStatus, name="recovery_status_enum"),
        nullable=False,
        default=RecoveryStatus.PENDING,
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_result: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    execution_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    trigger_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=30, server_default="30")
    result: Mapped[str | None] = mapped_column(Text, nullable=True)

    charger = relationship("Charger", back_populates="recovery_actions")
    fault = relationship("Fault", back_populates="recovery_actions")
    alerts = relationship("Alert", back_populates="recovery_action")
