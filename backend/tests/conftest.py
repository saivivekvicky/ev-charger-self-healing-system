"""Pytest fixtures for database tests."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import Base
from app.models import Charger, ChargerStatus, Fault, FaultSeverity, FaultStatus, RecoveryAction, RecoveryStatus, Telemetry


@pytest.fixture()
def sqlite_session() -> Session:
    """Provide an isolated in-memory session for model behavior tests."""
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def charger_seed(sqlite_session: Session) -> Charger:
    """Create a sample charger row for related entity tests."""
    charger = Charger(
        charger_code="EV-CH-1001",
        charger_name="Central Plaza Charger",
        location="Bengaluru",
        latitude=12.9716,
        longitude=77.5946,
        charger_type="DC_FAST",
        maximum_power_kw=120.0,
        status=ChargerStatus.ONLINE,
        health_score=98.5,
        last_heartbeat=datetime.now(tz=timezone.utc),
    )
    sqlite_session.add(charger)
    sqlite_session.commit()
    sqlite_session.refresh(charger)
    return charger


@pytest.fixture()
def fault_seed(sqlite_session: Session, charger_seed: Charger) -> Fault:
    """Create a sample fault row for recovery action tests."""
    fault = Fault(
        charger_id=charger_seed.id,
        fault_code="F-OVHT-01",
        fault_type="OVERHEAT",
        severity=FaultSeverity.HIGH,
        description="Thermal spike detected in power module.",
        status=FaultStatus.OPEN,
    )
    sqlite_session.add(fault)
    sqlite_session.commit()
    sqlite_session.refresh(fault)
    return fault


@pytest.fixture()
def telemetry_seed(sqlite_session: Session, charger_seed: Charger) -> Telemetry:
    """Create a sample telemetry row for relationship tests."""
    telemetry = Telemetry(
        charger_id=charger_seed.id,
        voltage=415.0,
        current=121.5,
        power_kw=50.4,
        temperature=34.8,
        frequency=50.0,
        energy_delivered=355.8,
    )
    sqlite_session.add(telemetry)
    sqlite_session.commit()
    sqlite_session.refresh(telemetry)
    return telemetry


@pytest.fixture()
def recovery_seed(sqlite_session: Session, charger_seed: Charger, fault_seed: Fault) -> RecoveryAction:
    """Create a sample recovery action row for insertion tests."""
    action = RecoveryAction(
        charger_id=charger_seed.id,
        fault_id=fault_seed.id,
        action_type="RESTART_MODULE",
        description="Restarted the thermal management module.",
        attempt_number=1,
        status=RecoveryStatus.IN_PROGRESS,
    )
    sqlite_session.add(action)
    sqlite_session.commit()
    sqlite_session.refresh(action)
    return action
