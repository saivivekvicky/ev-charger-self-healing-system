"""Charger model definition."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from sqlalchemy import DateTime, Enum as SqlEnum, Float, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class ChargerStatus(str, Enum):
    ONLINE = "ONLINE"
    OFFLINE = "OFFLINE"
    WARNING = "WARNING"
    FAULTY = "FAULTY"
    RECOVERING = "RECOVERING"


class Charger(Base):
    __tablename__ = "chargers"

    __table_args__ = (
        Index("ix_chargers_status", "status"),
        Index("ix_chargers_location", "location"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    charger_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    charger_name: Mapped[str] = mapped_column(String(128), nullable=False)
    location: Mapped[str] = mapped_column(String(255), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    charger_type: Mapped[str] = mapped_column(String(64), nullable=False)
    maximum_power_kw: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[ChargerStatus] = mapped_column(
        SqlEnum(ChargerStatus, name="charger_status_enum"),
        nullable=False,
        default=ChargerStatus.OFFLINE,
    )
    health_score: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    last_heartbeat: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    telemetry_records = relationship("Telemetry", back_populates="charger", cascade="all, delete-orphan")
    status_history = relationship("ChargerStatusHistory", back_populates="charger", cascade="all, delete-orphan")
    faults = relationship("Fault", back_populates="charger", cascade="all, delete-orphan")
    recovery_actions = relationship("RecoveryAction", back_populates="charger", cascade="all, delete-orphan")
    predictions = relationship("Prediction", back_populates="charger", cascade="all, delete-orphan")
    alerts = relationship("Alert", back_populates="charger")
    notifications = relationship("Notification", back_populates="charger")
