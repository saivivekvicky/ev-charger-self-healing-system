"""Charger status transition history model."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Enum as SqlEnum, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base
from app.models.charger import ChargerStatus


class ChargerStatusHistory(Base):
    __tablename__ = "charger_status_history"

    __table_args__ = (
        Index("ix_charger_status_history_charger_time", "charger_id", "changed_at"),
        Index("ix_charger_status_history_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_id: Mapped[int] = mapped_column(ForeignKey("chargers.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[ChargerStatus] = mapped_column(SqlEnum(ChargerStatus, name="charger_status_enum"), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="HEALTH_EVAL", server_default="HEALTH_EVAL")

    charger = relationship("Charger", back_populates="status_history")
