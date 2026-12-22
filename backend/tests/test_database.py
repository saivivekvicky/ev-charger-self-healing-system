"""Database integration tests for EV Charger backend models and connectivity."""

from __future__ import annotations

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.db.database import verify_database_connectivity
from app.models import Charger, Fault, RecoveryAction, Telemetry


def test_database_connectivity_shape() -> None:
    """Verify connectivity check returns expected response structure."""
    result = verify_database_connectivity()

    assert "database_status" in result
    assert "connection_status" in result
    assert "timestamp" in result
    assert result["database_status"] in {"available", "unavailable"}
    assert result["connection_status"] in {"connected", "disconnected"}


def test_table_creation(sqlite_session: Session) -> None:
    """Verify all required tables exist after metadata creation."""
    inspector = inspect(sqlite_session.bind)
    tables = set(inspector.get_table_names())

    assert "chargers" in tables
    assert "telemetry" in tables
    assert "faults" in tables
    assert "recovery_actions" in tables
    assert "charger_status_history" in tables
    assert "predictions" in tables
    assert "alerts" in tables
    assert "notifications" in tables


def test_charger_insertion(sqlite_session: Session, telemetry_seed: Telemetry) -> None:
    """Verify charger insertion works correctly."""
    charger = sqlite_session.get(Charger, telemetry_seed.charger_id)

    assert charger is not None
    assert charger.charger_code == "EV-CH-1001"


def test_telemetry_insertion(sqlite_session: Session, telemetry_seed: Telemetry) -> None:
    """Verify telemetry insertion and FK linkage to charger."""
    saved = sqlite_session.get(Telemetry, telemetry_seed.id)

    assert saved is not None
    assert saved.charger_id == telemetry_seed.charger_id
    assert saved.power_kw == 50.4


def test_charger_to_telemetry_relationship(sqlite_session: Session, telemetry_seed: Telemetry) -> None:
    """Verify one-to-many relationship from charger to telemetry records."""
    charger = telemetry_seed.charger

    assert charger is not None
    assert len(charger.telemetry_records) == 1
    assert charger.telemetry_records[0].id == telemetry_seed.id


def test_fault_insertion(sqlite_session: Session, fault_seed: Fault) -> None:
    """Verify fault row is inserted and accessible."""
    saved = sqlite_session.get(Fault, fault_seed.id)

    assert saved is not None
    assert saved.fault_code == "F-OVHT-01"
    assert saved.charger_id == fault_seed.charger_id


def test_recovery_action_insertion(sqlite_session: Session, recovery_seed: RecoveryAction) -> None:
    """Verify recovery action insertion and fault linkage."""
    saved = sqlite_session.get(RecoveryAction, recovery_seed.id)

    assert saved is not None
    assert saved.fault_id == recovery_seed.fault_id
    assert saved.charger_id == recovery_seed.charger_id
    assert saved.fault is not None
