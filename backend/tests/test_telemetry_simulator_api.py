"""Telemetry monitoring and simulation API tests."""

from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.database import Base, get_db
from app.main import app
from app.models import Charger, ChargerStatus, Telemetry
from app.services.ai_fault_detection_service import settings as ai_settings
from app.services.recovery_execution_service import settings as recovery_settings
from app.services.telemetry_simulator import get_fault_injection_service, get_telemetry_simulator


@pytest.fixture()
def telemetry_env(tmp_path: Any):
    db_file = tmp_path / "telemetry_api_test.db"
    engine = create_engine(
        f"sqlite+pysqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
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
    simulator.configure(session_factory=TestingSessionLocal, random_seed=123)

    for fault in get_fault_injection_service().get_active_faults():
        get_fault_injection_service().clear_fault(fault.charger_id)

    original_recovery_auto = recovery_settings.RECOVERY_AUTO_TRIGGER_ENABLED
    original_ai_recovery_auto = ai_settings.RECOVERY_AUTO_TRIGGER_ENABLED
    recovery_settings.RECOVERY_AUTO_TRIGGER_ENABLED = False
    ai_settings.RECOVERY_AUTO_TRIGGER_ENABLED = False

    with TestClient(app) as client:
        yield client, TestingSessionLocal

        status_payload = client.get("/api/v1/simulator/status").json()
        if status_payload["is_running"]:
            client.post("/api/v1/simulator/stop")

    app.dependency_overrides.clear()
    recovery_settings.RECOVERY_AUTO_TRIGGER_ENABLED = original_recovery_auto
    ai_settings.RECOVERY_AUTO_TRIGGER_ENABLED = original_ai_recovery_auto
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _create_charger(client: TestClient, code: str, name: str = "Tele Charger", charger_type: str = "AC_FAST") -> dict[str, Any]:
    response = client.post(
        "/api/v1/chargers",
        json={
            "charger_code": code,
            "charger_name": name,
            "location": "Hyderabad",
            "latitude": 17.385,
            "longitude": 78.4867,
            "charger_type": charger_type,
            "maximum_power_kw": 120.0,
            "status": "OFFLINE",
            "health_score": 95.0,
        },
    )
    assert response.status_code == 201
    return response.json()


def _telemetry_payload(charger_id: int, **overrides: Any) -> dict[str, Any]:
    payload = {
        "charger_id": charger_id,
        "voltage": 410.0,
        "current": 95.0,
        "power_kw": 39.0,
        "temperature": 36.0,
        "frequency": 50.0,
        "energy_delivered": 2.4,
        "timestamp": datetime.now(tz=timezone.utc).isoformat(),
    }
    payload.update(overrides)
    return payload


def test_submit_valid_telemetry(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    charger = _create_charger(client, "TM-001")

    response = client.post("/api/v1/telemetry", json=_telemetry_payload(charger["id"]))

    assert response.status_code == 201
    body = response.json()
    assert body["charger_id"] == charger["id"]
    assert body["voltage"] == 410.0


def test_reject_invalid_telemetry(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    charger = _create_charger(client, "TM-002")

    response = client.post("/api/v1/telemetry", json=_telemetry_payload(charger["id"], current=-1))

    assert response.status_code == 422


def test_reject_telemetry_for_nonexistent_charger(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env

    response = client.post("/api/v1/telemetry", json=_telemetry_payload(99999))

    assert response.status_code == 404


def test_retrieve_telemetry_history(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    charger = _create_charger(client, "TM-003")

    for minute in [0, 5, 10]:
        client.post(
            "/api/v1/telemetry",
            json=_telemetry_payload(charger["id"], timestamp=f"2026-12-18T12:{minute:02d}:00Z", power_kw=35 + minute),
        )

    response = client.get(
        f"/api/v1/telemetry/charger/{charger['id']}/history",
        params={"start_time": "2026-12-18T12:00:00Z", "end_time": "2026-12-18T12:30:00Z", "interval_minutes": 10},
    )

    assert response.status_code == 200
    assert len(response.json()["points"]) >= 2


def test_retrieve_latest_telemetry(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    charger = _create_charger(client, "TM-004")

    client.post("/api/v1/telemetry", json=_telemetry_payload(charger["id"], timestamp="2026-12-18T12:00:00Z", temperature=33.0))
    client.post("/api/v1/telemetry", json=_telemetry_payload(charger["id"], timestamp="2026-12-18T12:10:00Z", temperature=37.0))

    response = client.get(f"/api/v1/telemetry/charger/{charger['id']}/latest")

    assert response.status_code == 200
    assert response.json()["latest"]["temperature"] == 37.0


def test_retrieve_telemetry_statistics(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    charger = _create_charger(client, "TM-005")

    client.post("/api/v1/telemetry", json=_telemetry_payload(charger["id"], voltage=390, current=90, power_kw=35, temperature=34, energy_delivered=4.0))
    client.post("/api/v1/telemetry", json=_telemetry_payload(charger["id"], voltage=410, current=100, power_kw=40, temperature=38, energy_delivered=5.0))

    response = client.get(f"/api/v1/telemetry/charger/{charger['id']}/statistics")

    assert response.status_code == 200
    body = response.json()
    assert body["total_records"] == 2
    assert body["average_voltage"] == 400.0


def test_telemetry_pagination(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    charger = _create_charger(client, "TM-006")

    for index in range(1, 13):
        client.post(
            "/api/v1/telemetry",
            json=_telemetry_payload(charger["id"], timestamp=f"2026-12-18T12:{index:02d}:00Z", energy_delivered=float(index)),
        )

    response = client.get(f"/api/v1/telemetry/charger/{charger['id']}", params={"page": 2, "page_size": 5})

    assert response.status_code == 200
    body = response.json()
    assert body["page"] == 2
    assert body["page_size"] == 5
    assert body["total"] == 12
    assert len(body["items"]) == 5


def test_start_simulation(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    _create_charger(client, "TM-007")

    response = client.post("/api/v1/simulator/start", json={"interval_seconds": 1})

    assert response.status_code == 200
    assert response.json()["is_running"] is True


def test_prevent_duplicate_simulation_start(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    _create_charger(client, "TM-008")

    first = client.post("/api/v1/simulator/start", json={"interval_seconds": 1})
    second = client.post("/api/v1/simulator/start", json={"interval_seconds": 1})

    assert first.status_code == 200
    assert second.status_code == 409


def test_stop_simulation(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    _create_charger(client, "TM-009")
    client.post("/api/v1/simulator/start", json={"interval_seconds": 1})

    response = client.post("/api/v1/simulator/stop")

    assert response.status_code == 200
    assert response.json()["is_running"] is False


def test_retrieve_simulation_status(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env

    response = client.get("/api/v1/simulator/status")

    assert response.status_code == 200
    assert "is_running" in response.json()


def test_generate_telemetry_for_multiple_chargers(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    ch1 = _create_charger(client, "TM-010")
    ch2 = _create_charger(client, "TM-011")

    client.post("/api/v1/simulator/start", json={"interval_seconds": 1, "charger_ids": [ch1["id"], ch2["id"]]})
    time.sleep(1.3)
    client.post("/api/v1/simulator/stop")

    t1 = client.get(f"/api/v1/telemetry/charger/{ch1['id']}").json()["total"]
    t2 = client.get(f"/api/v1/telemetry/charger/{ch2['id']}").json()["total"]
    assert t1 > 0
    assert t2 > 0


def test_inject_overheating_fault(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    charger = _create_charger(client, "TM-012")

    response = client.post(
        "/api/v1/simulator/inject-fault",
        json={"charger_id": charger["id"], "fault_type": "OVERHEATING", "duration_seconds": 60, "severity": "HIGH"},
    )

    assert response.status_code == 200
    assert response.json()["fault_type"] == "OVERHEATING"


def test_inject_low_voltage_fault(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    charger = _create_charger(client, "TM-013")

    response = client.post(
        "/api/v1/simulator/inject-fault",
        json={"charger_id": charger["id"], "fault_type": "LOW_VOLTAGE", "duration_seconds": 60, "severity": "MEDIUM"},
    )

    assert response.status_code == 200
    assert response.json()["fault_type"] == "LOW_VOLTAGE"


def test_inject_overcurrent_fault(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    charger = _create_charger(client, "TM-014")

    response = client.post(
        "/api/v1/simulator/inject-fault",
        json={"charger_id": charger["id"], "fault_type": "OVERCURRENT", "duration_seconds": 60, "severity": "CRITICAL"},
    )

    assert response.status_code == 200
    assert response.json()["fault_type"] == "OVERCURRENT"


def test_inject_communication_failure_fault(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    charger = _create_charger(client, "TM-015")

    response = client.post(
        "/api/v1/simulator/inject-fault",
        json={
            "charger_id": charger["id"],
            "fault_type": "COMMUNICATION_FAILURE",
            "duration_seconds": 30,
            "severity": "HIGH",
        },
    )

    assert response.status_code == 200
    assert response.json()["fault_type"] == "COMMUNICATION_FAILURE"


def test_clear_injected_fault(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    charger = _create_charger(client, "TM-016")

    client.post(
        "/api/v1/simulator/inject-fault",
        json={"charger_id": charger["id"], "fault_type": "OVERHEATING", "duration_seconds": 60, "severity": "LOW"},
    )
    response = client.post("/api/v1/simulator/clear-fault", json={"charger_id": charger["id"]})

    assert response.status_code == 200
    assert response.json()["cleared"] is True


def test_verify_charger_health_score(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    charger = _create_charger(client, "TM-017")

    client.post("/api/v1/telemetry", json=_telemetry_payload(charger["id"], temperature=85.0, voltage=300.0, current=200.0))
    charger_after = client.get(f"/api/v1/chargers/{charger['id']}").json()

    assert charger_after["health_score"] < 95.0


def test_verify_charger_status_transitions(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    charger = _create_charger(client, "TM-018")

    client.post("/api/v1/telemetry", json=_telemetry_payload(charger["id"], temperature=70.0))
    warning_state = client.get(f"/api/v1/chargers/{charger['id']}").json()

    client.post("/api/v1/telemetry", json=_telemetry_payload(charger["id"], temperature=35.0))
    recovered_state = client.get(f"/api/v1/chargers/{charger['id']}").json()

    assert warning_state["status"] in {"WARNING", "FAULTY"}
    assert recovered_state["status"] == "ONLINE"


def test_verify_utc_timestamps(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = telemetry_env
    charger = _create_charger(client, "TM-019")

    response = client.post("/api/v1/telemetry", json=_telemetry_payload(charger["id"], timestamp="2026-12-18T12:00:00"))

    assert response.status_code == 201
    parsed = datetime.fromisoformat(response.json()["timestamp"].replace("Z", "+00:00"))
    assert parsed.tzinfo is not None


def test_simulation_error_for_one_charger_does_not_stop_others(telemetry_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, session_factory = telemetry_env
    valid = _create_charger(client, "TM-020")

    db = session_factory()
    db.add(
        Charger(
            charger_code="TM-BAD-001",
            charger_name="Broken Config Charger",
            location="Test",
            latitude=10.0,
            longitude=10.0,
            charger_type="DC_FAST",
            maximum_power_kw=0.0,
            status=ChargerStatus.ONLINE,
            health_score=90.0,
            last_heartbeat=datetime.now(),
        )
    )
    db.commit()
    db.close()

    start_response = client.post("/api/v1/simulator/start", json={"interval_seconds": 1})
    assert start_response.status_code == 200

    time.sleep(1.4)
    stop_response = client.post("/api/v1/simulator/stop")
    assert stop_response.status_code == 200

    total_valid = client.get(f"/api/v1/telemetry/charger/{valid['id']}").json()["total"]
    assert total_valid > 0
