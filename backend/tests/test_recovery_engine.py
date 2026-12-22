"""Automated self-healing and recovery engine tests."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.database import Base, get_db
from app.main import app
from app.models import Fault, FaultSeverity, FaultStatus, RecoveryAction, RecoveryStatus, Telemetry
from app.services.ai_fault_detection_service import MODEL_MANAGER
from app.services.recovery_execution_service import settings as recovery_settings
from app.services.recovery_strategy_service import RecoveryStrategyService
from app.services.telemetry_simulator import get_fault_injection_service, get_telemetry_simulator


@pytest.fixture()
def recovery_env(tmp_path: Any):
    db_file = tmp_path / "recovery_engine_test.db"
    engine = create_engine(f"sqlite+pysqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    simulator = get_telemetry_simulator()
    simulator.configure(session_factory=TestingSessionLocal, random_seed=777)

    for fault in get_fault_injection_service().get_active_faults():
        get_fault_injection_service().clear_fault(fault.charger_id)

    MODEL_MANAGER.detector._trained = False
    MODEL_MANAGER.model_version = "untrained"
    MODEL_MANAGER.training_status = "idle"
    MODEL_MANAGER.model_status = "not_loaded"

    with TestClient(app) as client:
        yield client, TestingSessionLocal

        status_payload = client.get("/api/v1/simulator/status").json()
        if status_payload["is_running"]:
            client.post("/api/v1/simulator/stop")

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def recovery_settings_override(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(recovery_settings, "RECOVERY_MAX_RETRIES", 3)
    monkeypatch.setattr(recovery_settings, "RECOVERY_TIMEOUT_SECONDS", 30)
    monkeypatch.setattr(recovery_settings, "RECOVERY_AUTO_TRIGGER_ENABLED", True)


def _create_charger(client: TestClient, code: str, charger_type: str = "AC_FAST") -> dict[str, Any]:
    response = client.post(
        "/api/v1/chargers",
        json={
            "charger_code": code,
            "charger_name": "Recovery Test Charger",
            "location": "Chennai",
            "latitude": 13.0827,
            "longitude": 80.2707,
            "charger_type": charger_type,
            "maximum_power_kw": 120.0,
            "status": "OFFLINE",
            "health_score": 95.0,
        },
    )
    assert response.status_code == 201
    return response.json()


def _post_telemetry(client: TestClient, charger_id: int, **overrides: Any) -> None:
    payload = {
        "charger_id": charger_id,
        "voltage": 415.0,
        "current": 80.0,
        "power_kw": 40.0,
        "temperature": 35.0,
        "frequency": 50.0,
        "energy_delivered": 2.0,
        "timestamp": datetime.now(tz=timezone.utc).isoformat(),
    }
    payload.update(overrides)
    response = client.post("/api/v1/telemetry", json=payload)
    assert response.status_code == 201


def _create_fault(
    session_factory: sessionmaker[Session],
    *,
    charger_id: int,
    fault_type: str,
    severity: FaultSeverity = FaultSeverity.HIGH,
    status: FaultStatus = FaultStatus.OPEN,
) -> Fault:
    db = session_factory()
    fault = Fault(
        charger_id=charger_id,
        fault_code=f"FT-{fault_type[:5]}-{charger_id}",
        fault_type=fault_type,
        severity=severity,
        description=f"{fault_type} detected",
        status=status,
    )
    db.add(fault)
    db.commit()
    db.refresh(fault)
    db.expunge(fault)
    db.close()
    return fault


def test_strategy_selection_for_supported_fault_types() -> None:
    service = RecoveryStrategyService()
    for fault_type in [
        "OVERHEATING",
        "LOW_VOLTAGE",
        "OVERCURRENT",
        "COMMUNICATION_FAILURE",
        "POWER_FLUCTUATION",
    ]:
        strategy = service.select(fault_type=fault_type, severity="HIGH", timeout_seconds=30)
        assert strategy.fault_type == fault_type
        assert strategy.timeout_seconds == 30


@pytest.mark.parametrize(
    ("fault_type", "telemetry_overrides"),
    [
        ("OVERHEATING", {"temperature": 92.0, "power_kw": 75.0}),
        ("LOW_VOLTAGE", {"voltage": 300.0}),
        ("OVERCURRENT", {"current": 250.0, "power_kw": 110.0}),
        ("COMMUNICATION_FAILURE", {"temperature": 36.0}),
        ("POWER_FLUCTUATION", {"power_kw": 10.0, "current": 20.0}),
    ],
)
def test_successful_simulated_recovery_for_all_supported_fault_types(
    recovery_env: tuple[TestClient, sessionmaker[Session]],
    recovery_settings_override: None,
    monkeypatch: pytest.MonkeyPatch,
    fault_type: str,
    telemetry_overrides: dict[str, float],
) -> None:
    monkeypatch.setattr(recovery_settings, "RECOVERY_AUTO_TRIGGER_ENABLED", False)
    client, session_factory = recovery_env
    charger = _create_charger(client, f"RC-S-{fault_type[:4]}")

    if fault_type == "POWER_FLUCTUATION":
        for value in [10.0, 85.0, 12.0, 90.0, 11.0]:
            _post_telemetry(client, charger["id"], power_kw=value, current=value * 2)
    elif fault_type == "COMMUNICATION_FAILURE":
        _post_telemetry(client, charger["id"], **telemetry_overrides)
    else:
        _post_telemetry(client, charger["id"], **telemetry_overrides)

    fault = _create_fault(session_factory, charger_id=charger["id"], fault_type=fault_type)

    if fault_type == "COMMUNICATION_FAILURE":
        db = session_factory()
        latest = db.scalar(select(Telemetry).where(Telemetry.charger_id == charger["id"]).order_by(Telemetry.timestamp.desc()).limit(1))
        assert latest is not None
        latest.timestamp = datetime.now(tz=timezone.utc).replace(year=2025)
        db.commit()
        db.close()

    response = client.post(f"/api/v1/recovery/execute/{fault.id}")

    assert response.status_code == 201
    body = response.json()["action"]
    assert body["status"] == "SUCCESS"
    assert body["verification_result"] is True


def test_genuine_recovery_verification_failure(
    recovery_env: tuple[TestClient, sessionmaker[Session]],
    recovery_settings_override: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(recovery_settings, "RECOVERY_AUTO_TRIGGER_ENABLED", False)
    client, session_factory = recovery_env
    charger = _create_charger(client, "RC-FAIL")
    _post_telemetry(client, charger["id"], voltage=300.0)

    fault = _create_fault(session_factory, charger_id=charger["id"], fault_type="LOW_VOLTAGE")
    executed = client.post(f"/api/v1/recovery/execute/{fault.id}")
    assert executed.status_code == 201
    action_id = executed.json()["action"]["id"]

    _post_telemetry(client, charger["id"], voltage=290.0)
    response = client.post(f"/api/v1/recovery/verify/{action_id}")

    assert response.status_code == 200
    action = response.json()["action"]
    assert action["status"] == "FAILED"
    assert action["verification_result"] is False


def test_manual_verification_success_and_failure(
    recovery_env: tuple[TestClient, sessionmaker[Session]],
    recovery_settings_override: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(recovery_settings, "RECOVERY_AUTO_TRIGGER_ENABLED", False)
    client, session_factory = recovery_env
    charger = _create_charger(client, "RC-003")

    _post_telemetry(client, charger["id"], voltage=300.0)
    fault = _create_fault(session_factory, charger_id=charger["id"], fault_type="LOW_VOLTAGE")

    db = session_factory()
    action = RecoveryAction(
        charger_id=charger["id"],
        fault_id=fault.id,
        action_type="POWER_SUPPLY_STABILIZATION",
        description="manual verify",
        attempt_number=1,
        status=RecoveryStatus.FAILED,
    )
    db.add(action)
    db.commit()
    db.refresh(action)
    action_id = action.id
    db.close()

    _post_telemetry(client, charger["id"], voltage=430.0)
    ok_response = client.post(f"/api/v1/recovery/verify/{action_id}")
    assert ok_response.status_code == 200
    assert ok_response.json()["action"]["verification_result"] is True

    _post_telemetry(client, charger["id"], temperature=95.0)
    overheating = _create_fault(session_factory, charger_id=charger["id"], fault_type="OVERHEATING")

    db = session_factory()
    failed_action = RecoveryAction(
        charger_id=charger["id"],
        fault_id=overheating.id,
        action_type="COOLING_AND_LOAD_REDUCTION",
        description="manual verify fail",
        attempt_number=1,
        status=RecoveryStatus.IN_PROGRESS,
    )
    db.add(failed_action)
    db.commit()
    db.refresh(failed_action)
    failed_action_id = failed_action.id
    db.close()

    fail_response = client.post(f"/api/v1/recovery/verify/{failed_action_id}")
    assert fail_response.status_code == 200
    assert fail_response.json()["action"]["verification_result"] is False


def test_retry_limit_enforcement(
    recovery_env: tuple[TestClient, sessionmaker[Session]],
    recovery_settings_override: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(recovery_settings, "RECOVERY_AUTO_TRIGGER_ENABLED", False)
    client, session_factory = recovery_env
    charger = _create_charger(client, "RC-004")
    _post_telemetry(client, charger["id"], temperature=90.0)

    fault = _create_fault(session_factory, charger_id=charger["id"], fault_type="OVERHEATING")

    db = session_factory()
    for attempt in range(1, recovery_settings.RECOVERY_MAX_RETRIES + 1):
        db.add(
            RecoveryAction(
                charger_id=charger["id"],
                fault_id=fault.id,
                action_type="COOLING_AND_LOAD_REDUCTION",
                description="historical failure",
                attempt_number=attempt,
                retry_count=attempt - 1,
                max_retries=recovery_settings.RECOVERY_MAX_RETRIES,
                status=RecoveryStatus.FAILED,
                verification_result=False,
            )
        )
    db.commit()
    db.close()

    response = client.post(f"/api/v1/recovery/execute/{fault.id}")
    assert response.status_code == 409


def test_duplicate_simultaneous_recovery_prevention(
    recovery_env: tuple[TestClient, sessionmaker[Session]],
    recovery_settings_override: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(recovery_settings, "RECOVERY_AUTO_TRIGGER_ENABLED", False)
    client, session_factory = recovery_env
    charger = _create_charger(client, "RC-005")
    _post_telemetry(client, charger["id"], temperature=90.0)

    fault = _create_fault(session_factory, charger_id=charger["id"], fault_type="OVERHEATING")

    db = session_factory()
    db.add(
        RecoveryAction(
            charger_id=charger["id"],
            fault_id=fault.id,
            action_type="COOLING_AND_LOAD_REDUCTION",
            description="active recovery",
            attempt_number=1,
            status=RecoveryStatus.IN_PROGRESS,
        )
    )
    db.commit()
    db.close()

    response = client.post(f"/api/v1/recovery/execute/{fault.id}")
    assert response.status_code == 409


def test_missing_fault_handling(
    recovery_env: tuple[TestClient, sessionmaker[Session]],
    recovery_settings_override: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(recovery_settings, "RECOVERY_AUTO_TRIGGER_ENABLED", False)
    client, _ = recovery_env
    response = client.post("/api/v1/recovery/execute/999999")
    assert response.status_code == 404


def test_recovery_history_and_actions_filter_api(
    recovery_env: tuple[TestClient, sessionmaker[Session]],
    recovery_settings_override: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(recovery_settings, "RECOVERY_AUTO_TRIGGER_ENABLED", False)
    client, session_factory = recovery_env
    charger = _create_charger(client, "RC-006")

    low = _create_fault(session_factory, charger_id=charger["id"], fault_type="LOW_VOLTAGE")
    high = _create_fault(session_factory, charger_id=charger["id"], fault_type="OVERHEATING")

    db = session_factory()
    db.add(
        RecoveryAction(
            charger_id=charger["id"],
            fault_id=low.id,
            action_type="POWER_SUPPLY_STABILIZATION",
            description="done",
            attempt_number=1,
            status=RecoveryStatus.SUCCESS,
            verification_result=True,
        )
    )
    db.add(
        RecoveryAction(
            charger_id=charger["id"],
            fault_id=high.id,
            action_type="COOLING_AND_LOAD_REDUCTION",
            description="failed",
            attempt_number=1,
            status=RecoveryStatus.FAILED,
            verification_result=False,
        )
    )
    db.commit()
    db.close()

    history = client.get(f"/api/v1/recovery/charger/{charger['id']}/history")
    assert history.status_code == 200
    assert history.json()["total"] == 2

    filtered = client.get("/api/v1/recovery/actions", params={"charger_id": charger["id"], "status": "FAILED"})
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["status"] == "FAILED"


def test_automatic_recovery_integration(
    recovery_env: tuple[TestClient, sessionmaker[Session]],
    recovery_settings_override: None,
) -> None:
    client, session_factory = recovery_env
    charger = _create_charger(client, "RC-007")

    _post_telemetry(client, charger["id"], temperature=91.0)

    db = session_factory()
    fault = db.scalar(select(Fault).where(Fault.charger_id == charger["id"], Fault.fault_type == "OVERHEATING"))
    assert fault is not None

    actions = list(db.scalars(select(RecoveryAction).where(RecoveryAction.fault_id == fault.id)).all())
    assert len(actions) >= 1
    assert all(action.trigger_source == "AUTO" for action in actions)
    db.close()


def test_simulator_fault_persistence_is_cleared_during_recovery(
    recovery_env: tuple[TestClient, sessionmaker[Session]],
    recovery_settings_override: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(recovery_settings, "RECOVERY_AUTO_TRIGGER_ENABLED", False)
    client, session_factory = recovery_env
    charger = _create_charger(client, "RC-SIM")

    inject = client.post(
        "/api/v1/simulator/inject-fault",
        json={
            "charger_id": charger["id"],
            "fault_type": "POWER_FLUCTUATION",
            "duration_seconds": 120,
            "severity": "HIGH",
        },
    )
    assert inject.status_code == 200

    for value in [9.0, 88.0, 11.0, 92.0, 10.0]:
        _post_telemetry(client, charger["id"], power_kw=value, current=value * 2)

    fault = _create_fault(session_factory, charger_id=charger["id"], fault_type="POWER_FLUCTUATION")
    executed = client.post(f"/api/v1/recovery/execute/{fault.id}")
    assert executed.status_code == 201

    injected_after = client.get("/api/v1/simulator/injected-faults")
    assert injected_after.status_code == 200
    assert all(item["charger_id"] != charger["id"] for item in injected_after.json())
