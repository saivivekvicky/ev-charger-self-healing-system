"""AI engine and fault diagnosis integration tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import time
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.ai_engine.anomaly_detector import IsolationForestDetector
from app.ai_engine.feature_engineering import FeatureEngineer
from app.db.database import Base, get_db
from app.main import app
from app.models import Charger, Fault, FaultStatus, Telemetry
from app.services.ai_fault_detection_service import MODEL_MANAGER, settings as ai_settings
from app.services.recovery_execution_service import settings as recovery_settings
from app.services.telemetry_simulator import get_fault_injection_service, get_telemetry_simulator


@pytest.fixture()
def ai_env(tmp_path: Any):
    db_file = tmp_path / "ai_engine_test.db"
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
    simulator.configure(session_factory=TestingSessionLocal, random_seed=321)

    for fault in get_fault_injection_service().get_active_faults():
        get_fault_injection_service().clear_fault(fault.charger_id)

    MODEL_MANAGER.detector._trained = False
    MODEL_MANAGER.model_version = "untrained"
    MODEL_MANAGER.training_status = "idle"
    MODEL_MANAGER.model_status = "not_loaded"
    MODEL_MANAGER.evaluation_metrics = None

    original_recovery_auto = recovery_settings.RECOVERY_AUTO_TRIGGER_ENABLED
    original_ai_recovery_auto = ai_settings.RECOVERY_AUTO_TRIGGER_ENABLED
    recovery_settings.RECOVERY_AUTO_TRIGGER_ENABLED = False
    ai_settings.RECOVERY_AUTO_TRIGGER_ENABLED = False

    with TestClient(app) as client:
        yield client, TestingSessionLocal, tmp_path

        status_payload = client.get("/api/v1/simulator/status").json()
        if status_payload["is_running"]:
            client.post("/api/v1/simulator/stop")

    app.dependency_overrides.clear()
    recovery_settings.RECOVERY_AUTO_TRIGGER_ENABLED = original_recovery_auto
    ai_settings.RECOVERY_AUTO_TRIGGER_ENABLED = original_ai_recovery_auto
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _create_charger(client: TestClient, code: str, max_kw: float = 120.0) -> dict[str, Any]:
    response = client.post(
        "/api/v1/chargers",
        json={
            "charger_code": code,
            "charger_name": "AI Test Charger",
            "location": "Pune",
            "latitude": 18.52,
            "longitude": 73.85,
            "charger_type": "AC_FAST",
            "maximum_power_kw": max_kw,
            "status": "OFFLINE",
            "health_score": 95.0,
        },
    )
    assert response.status_code == 201
    return response.json()


def _telemetry(charger_id: int, **overrides: Any) -> dict[str, Any]:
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
    return payload


def test_feature_extraction() -> None:
    engineer = FeatureEngineer()
    charger = Charger(
        charger_code="F-1",
        charger_name="Feature",
        location="X",
        latitude=0,
        longitude=0,
        charger_type="AC_FAST",
        maximum_power_kw=120,
        status="ONLINE",
        health_score=90,
        last_heartbeat=datetime.now(tz=timezone.utc),
    )
    telemetry = Telemetry(
        charger_id=1,
        voltage=410,
        current=75,
        power_kw=38,
        temperature=36,
        frequency=50,
        energy_delivered=2,
        timestamp=datetime.now(tz=timezone.utc),
    )
    features = engineer.extract(charger=charger, telemetry=telemetry, history=[telemetry], now=datetime.now(tz=timezone.utc))
    assert "voltage_deviation" in features
    assert features["telemetry_availability"] == 1.0


def test_missing_telemetry_handling() -> None:
    engineer = FeatureEngineer()
    charger = Charger(
        charger_code="F-2",
        charger_name="Feature",
        location="X",
        latitude=0,
        longitude=0,
        charger_type="AC_FAST",
        maximum_power_kw=100,
        status="ONLINE",
        health_score=90,
        last_heartbeat=datetime.now(tz=timezone.utc),
    )
    features = engineer.extract(charger=charger, telemetry=None, history=[])
    assert all(value == 0.0 for value in features.values())


def test_invalid_telemetry_handling(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    charger = _create_charger(client, "AI-001")
    response = client.post("/api/v1/telemetry", json=_telemetry(charger["id"], voltage=-1))
    assert response.status_code == 422


def test_isolation_forest_training_and_persistence(tmp_path: Path) -> None:
    detector = IsolationForestDetector(random_state=7)
    matrix = np.random.default_rng(42).normal(size=(80, 13))
    detector.train(matrix)
    assert detector.is_trained is True

    model_path = tmp_path / "iforest.pkl"
    detector.save(model_path)

    loaded = IsolationForestDetector(random_state=7)
    assert loaded.load(model_path) is True
    assert loaded.is_trained is True


def test_normal_telemetry_detection(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    charger = _create_charger(client, "AI-002")
    client.post("/api/v1/telemetry", json=_telemetry(charger["id"]))

    response = client.post(f"/api/v1/ai/analyse/{charger['id']}")
    assert response.status_code == 200
    assert isinstance(response.json()["detected_faults"], list)


def test_overheating_detection(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    charger = _create_charger(client, "AI-003")
    client.post("/api/v1/telemetry", json=_telemetry(charger["id"], temperature=90.0))
    response = client.post(f"/api/v1/ai/analyse/{charger['id']}")
    faults = [item["fault_type"] for item in response.json()["detected_faults"]]
    assert "OVERHEATING" in faults


def test_low_voltage_detection(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    charger = _create_charger(client, "AI-004")
    client.post("/api/v1/telemetry", json=_telemetry(charger["id"], voltage=300.0))
    response = client.post(f"/api/v1/ai/analyse/{charger['id']}")
    faults = [item["fault_type"] for item in response.json()["detected_faults"]]
    assert "LOW_VOLTAGE" in faults


def test_high_voltage_detection(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    charger = _create_charger(client, "AI-005")
    client.post("/api/v1/telemetry", json=_telemetry(charger["id"], voltage=520.0))
    response = client.post(f"/api/v1/ai/analyse/{charger['id']}")
    faults = [item["fault_type"] for item in response.json()["detected_faults"]]
    assert "HIGH_VOLTAGE" in faults


def test_overcurrent_detection(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    charger = _create_charger(client, "AI-006")
    client.post("/api/v1/telemetry", json=_telemetry(charger["id"], current=260.0, power_kw=95.0))
    response = client.post(f"/api/v1/ai/analyse/{charger['id']}")
    faults = [item["fault_type"] for item in response.json()["detected_faults"]]
    assert "OVERCURRENT" in faults


def test_power_fluctuation_detection(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    charger = _create_charger(client, "AI-007")
    for value in [10.0, 80.0, 12.0, 85.0, 11.0]:
        client.post("/api/v1/telemetry", json=_telemetry(charger["id"], power_kw=value, current=value * 2))
    response = client.post(f"/api/v1/ai/analyse/{charger['id']}")
    faults = [item["fault_type"] for item in response.json()["detected_faults"]]
    assert "POWER_FLUCTUATION" in faults


def test_communication_failure_detection(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, session_factory, _ = ai_env
    charger = _create_charger(client, "AI-008")

    old_ts = datetime.now(tz=timezone.utc) - timedelta(minutes=5)
    db = session_factory()
    db.add(
        Telemetry(
            charger_id=charger["id"],
            voltage=415.0,
            current=70.0,
            power_kw=35.0,
            temperature=34.0,
            frequency=50.0,
            energy_delivered=1.0,
            timestamp=old_ts,
        )
    )
    db.commit()
    db.close()

    response = client.post(f"/api/v1/ai/analyse/{charger['id']}")
    faults = [item["fault_type"] for item in response.json()["detected_faults"]]
    assert "COMMUNICATION_FAILURE" in faults


def test_unknown_anomaly_classification(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    charger = _create_charger(client, "AI-009")

    # train model quickly for anomaly inference
    for _ in range(60):
        client.post("/api/v1/telemetry", json=_telemetry(charger["id"], voltage=415.0, current=80.0, power_kw=40.0, temperature=35.0))
    train_resp = client.post("/api/v1/ai/model/train")
    assert train_resp.status_code == 200
    time.sleep(1.0)

    client.post("/api/v1/telemetry", json=_telemetry(charger["id"], voltage=420.0, current=85.0, power_kw=42.0, temperature=36.0))
    response = client.post(f"/api/v1/ai/analyse/{charger['id']}")
    assert response.status_code == 200


def test_fault_severity_and_confidence(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    charger = _create_charger(client, "AI-010")
    client.post("/api/v1/telemetry", json=_telemetry(charger["id"], temperature=95.0, current=260.0, voltage=290.0))
    response = client.post(f"/api/v1/ai/analyse/{charger['id']}")

    body = response.json()
    assert body["severity"] in {"HIGH", "CRITICAL"}
    assert 0 <= body["confidence_score"] <= 100


def test_diagnostic_recommendations(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    charger = _create_charger(client, "AI-011")
    client.post("/api/v1/telemetry", json=_telemetry(charger["id"], temperature=88.0))
    response = client.post(f"/api/v1/ai/analyse/{charger['id']}")
    assert response.status_code == 200
    assert len(response.json()["recommended_actions"]) > 0


def test_automatic_fault_persistence_and_duplicate_prevention(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, session_factory, _ = ai_env
    charger = _create_charger(client, "AI-012")

    client.post("/api/v1/telemetry", json=_telemetry(charger["id"], temperature=90.0))
    client.post("/api/v1/telemetry", json=_telemetry(charger["id"], temperature=91.0))

    db = session_factory()
    records = list(db.scalars(select(Fault).where(Fault.charger_id == charger["id"], Fault.fault_type == "OVERHEATING")).all())
    db.close()
    assert len(records) == 1


def test_fault_filtering_and_details_api(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    charger = _create_charger(client, "AI-013")
    client.post("/api/v1/telemetry", json=_telemetry(charger["id"], temperature=90.0))

    list_response = client.get("/api/v1/ai/faults", params={"charger_id": charger["id"], "fault_type": "OVERHEATING"})
    assert list_response.status_code == 200
    items = list_response.json()["items"]
    assert len(items) >= 1

    fault_id = items[0]["id"]
    details = client.get(f"/api/v1/ai/faults/{fault_id}")
    assert details.status_code == 200
    assert details.json()["fault_type"] == "OVERHEATING"


def test_ai_analyse_returns_persisted_fault_ids(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    charger = _create_charger(client, "AI-013A")
    client.post("/api/v1/telemetry", json=_telemetry(charger["id"], temperature=90.0))

    response = client.post(f"/api/v1/ai/analyse/{charger['id']}")
    assert response.status_code == 200

    detected_faults = response.json()["detected_faults"]
    assert len(detected_faults) >= 1
    assert all(item["fault_id"] is not None for item in detected_faults)


def test_ai_model_status_api(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    response = client.get("/api/v1/ai/model/status")
    assert response.status_code == 200
    assert "model_loaded" in response.json()


def test_ai_model_training_and_evaluation_api(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    charger = _create_charger(client, "AI-014")

    for idx in range(70):
        client.post(
            "/api/v1/telemetry",
            json=_telemetry(charger["id"], power_kw=35.0 + (idx % 4), current=70.0 + (idx % 6), temperature=33.0 + (idx % 3)),
        )

    train = client.post("/api/v1/ai/model/train")
    assert train.status_code == 200
    time.sleep(2.0)

    status_response = client.get("/api/v1/ai/model/status")
    assert status_response.status_code == 200
    assert status_response.json()["training_status"] in {"completed", "running", "queued"}

    eval_response = client.get("/api/v1/ai/model/evaluation")
    assert eval_response.status_code == 200
    body = eval_response.json()
    assert "available" in body


def test_graceful_operation_when_ml_unavailable(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, _, _ = ai_env
    charger = _create_charger(client, "AI-015")

    MODEL_MANAGER.detector._trained = False
    MODEL_MANAGER.model_status = "not_loaded"
    response = client.post("/api/v1/telemetry", json=_telemetry(charger["id"], temperature=85.0))

    assert response.status_code == 201


def test_fault_auto_resolution_requires_sustained_normals(ai_env: tuple[TestClient, sessionmaker[Session], Path]) -> None:
    client, session_factory, _ = ai_env
    charger = _create_charger(client, "AI-016")

    client.post("/api/v1/telemetry", json=_telemetry(charger["id"], temperature=90.0))

    for _ in range(2):
        client.post("/api/v1/telemetry", json=_telemetry(charger["id"], temperature=34.0))

    db = session_factory()
    fault = db.scalar(select(Fault).where(Fault.charger_id == charger["id"], Fault.fault_type == "OVERHEATING"))
    assert fault is not None
    assert fault.status != FaultStatus.RESOLVED

    client.post("/api/v1/telemetry", json=_telemetry(charger["id"], temperature=34.0))
    db.refresh(fault)
    assert fault.status == FaultStatus.RESOLVED
    db.close()
