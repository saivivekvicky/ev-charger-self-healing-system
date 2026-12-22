"""Analytics API and monitoring behavior tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.database import Base, get_db
from app.main import app
from app.models import (
    Charger,
    ChargerStatus,
    ChargerStatusHistory,
    Fault,
    FaultSeverity,
    FaultStatus,
    RecoveryAction,
    RecoveryStatus,
    Telemetry,
)
from app.services.ai_fault_detection_service import settings as ai_settings
from app.services.recovery_execution_service import settings as recovery_settings


@pytest.fixture()
def analytics_env(tmp_path: Any):
    db_file = tmp_path / "analytics_test.db"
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

    original_recovery_auto = recovery_settings.RECOVERY_AUTO_TRIGGER_ENABLED
    original_ai_recovery_auto = ai_settings.RECOVERY_AUTO_TRIGGER_ENABLED
    recovery_settings.RECOVERY_AUTO_TRIGGER_ENABLED = False
    ai_settings.RECOVERY_AUTO_TRIGGER_ENABLED = False

    with TestClient(app) as client:
        yield client, TestingSessionLocal

    recovery_settings.RECOVERY_AUTO_TRIGGER_ENABLED = original_recovery_auto
    ai_settings.RECOVERY_AUTO_TRIGGER_ENABLED = original_ai_recovery_auto
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def seeded_analytics(analytics_env: tuple[TestClient, sessionmaker[Session]]):
    client, session_factory = analytics_env
    now = datetime.now(tz=timezone.utc)

    db = session_factory()

    charger1 = Charger(
        charger_code="AN-001",
        charger_name="Analytics One",
        location="Pune",
        latitude=18.5204,
        longitude=73.8567,
        charger_type="AC_FAST",
        maximum_power_kw=120.0,
        status=ChargerStatus.ONLINE,
        health_score=92.0,
        last_heartbeat=now - timedelta(minutes=5),
    )
    charger2 = Charger(
        charger_code="AN-002",
        charger_name="Analytics Two",
        location="Mumbai",
        latitude=19.076,
        longitude=72.8777,
        charger_type="DC_FAST",
        maximum_power_kw=90.0,
        status=ChargerStatus.OFFLINE,
        health_score=35.0,
        last_heartbeat=now - timedelta(hours=3),
    )
    db.add_all([charger1, charger2])
    db.flush()

    telemetry_rows = [
        Telemetry(
            charger_id=charger1.id,
            voltage=412.0,
            current=82.0,
            power_kw=41.0,
            temperature=38.0,
            frequency=49.9,
            energy_delivered=2.2,
            timestamp=now - timedelta(minutes=10),
        ),
        Telemetry(
            charger_id=charger1.id,
            voltage=414.0,
            current=85.0,
            power_kw=42.5,
            temperature=39.0,
            frequency=50.1,
            energy_delivered=2.5,
            timestamp=now - timedelta(minutes=5),
        ),
        Telemetry(
            charger_id=charger2.id,
            voltage=710.0,
            current=60.0,
            power_kw=42.0,
            temperature=40.0,
            frequency=1.0,
            energy_delivered=1.8,
            timestamp=now - timedelta(hours=3),
        ),
    ]
    db.add_all(telemetry_rows)

    fault_active = Fault(
        charger_id=charger1.id,
        fault_code="FT-AN-1",
        fault_type="OVERHEATING",
        severity=FaultSeverity.HIGH,
        description="Thermal stress",
        status=FaultStatus.OPEN,
        detected_at=now - timedelta(hours=4),
    )
    fault_resolved_1 = Fault(
        charger_id=charger1.id,
        fault_code="FT-AN-2",
        fault_type="OVERHEATING",
        severity=FaultSeverity.MEDIUM,
        description="Recovered thermal event",
        status=FaultStatus.RESOLVED,
        detected_at=now - timedelta(hours=2),
        resolved_at=now - timedelta(hours=1),
    )
    fault_resolved_2 = Fault(
        charger_id=charger2.id,
        fault_code="FT-AN-3",
        fault_type="LOW_VOLTAGE",
        severity=FaultSeverity.MEDIUM,
        description="Recovered undervoltage",
        status=FaultStatus.RESOLVED,
        detected_at=now - timedelta(hours=3),
        resolved_at=now - timedelta(hours=2, minutes=30),
    )
    db.add_all([fault_active, fault_resolved_1, fault_resolved_2])
    db.flush()

    recovery_rows = [
        RecoveryAction(
            charger_id=charger1.id,
            fault_id=fault_resolved_1.id,
            action_type="COOLING_AND_LOAD_REDUCTION",
            description="attempt 1",
            attempt_number=1,
            retry_count=0,
            max_retries=3,
            status=RecoveryStatus.FAILED,
            started_at=now - timedelta(hours=2),
            completed_at=now - timedelta(hours=1, minutes=50),
            verification_result=False,
            result="verification_failed",
        ),
        RecoveryAction(
            charger_id=charger1.id,
            fault_id=fault_resolved_1.id,
            action_type="COOLING_AND_LOAD_REDUCTION",
            description="attempt 2",
            attempt_number=2,
            retry_count=1,
            max_retries=3,
            status=RecoveryStatus.SUCCESS,
            started_at=now - timedelta(hours=1, minutes=40),
            completed_at=now - timedelta(hours=1, minutes=35),
            verification_result=True,
            result="verification_passed",
        ),
        RecoveryAction(
            charger_id=charger2.id,
            fault_id=fault_resolved_2.id,
            action_type="POWER_SUPPLY_STABILIZATION",
            description="attempt 1",
            attempt_number=1,
            retry_count=0,
            max_retries=3,
            status=RecoveryStatus.FAILED,
            started_at=now - timedelta(hours=2, minutes=50),
            completed_at=now - timedelta(hours=2, minutes=40),
            verification_result=False,
            result="verification_failed",
        ),
        RecoveryAction(
            charger_id=charger1.id,
            fault_id=fault_active.id,
            action_type="COOLING_AND_LOAD_REDUCTION",
            description="active attempt",
            attempt_number=1,
            retry_count=0,
            max_retries=3,
            status=RecoveryStatus.IN_PROGRESS,
            started_at=now - timedelta(minutes=20),
            verification_result=None,
            result=None,
        ),
    ]
    db.add_all(recovery_rows)

    history_rows = [
        ChargerStatusHistory(charger_id=charger1.id, status=ChargerStatus.ONLINE, changed_at=now - timedelta(hours=24)),
        ChargerStatusHistory(charger_id=charger1.id, status=ChargerStatus.OFFLINE, changed_at=now - timedelta(hours=20)),
        ChargerStatusHistory(charger_id=charger1.id, status=ChargerStatus.ONLINE, changed_at=now - timedelta(hours=18)),
        ChargerStatusHistory(charger_id=charger1.id, status=ChargerStatus.WARNING, changed_at=now - timedelta(hours=8)),
        ChargerStatusHistory(charger_id=charger1.id, status=ChargerStatus.ONLINE, changed_at=now - timedelta(hours=2)),
        ChargerStatusHistory(charger_id=charger2.id, status=ChargerStatus.OFFLINE, changed_at=now - timedelta(hours=24)),
        ChargerStatusHistory(charger_id=charger2.id, status=ChargerStatus.ONLINE, changed_at=now - timedelta(hours=10)),
        ChargerStatusHistory(charger_id=charger2.id, status=ChargerStatus.OFFLINE, changed_at=now - timedelta(hours=6)),
    ]
    db.add_all(history_rows)

    db.commit()
    db.close()

    return {
        "charger1": charger1.id,
        "charger2": charger2.id,
        "now": now,
    }


def test_charger_health_calculation_and_stale_detection(seeded_analytics: dict[str, Any], analytics_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = analytics_env
    response = client.get("/api/v1/analytics/chargers/health")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2

    records = {item["charger_id"]: item for item in body["items"]}
    assert records[seeded_analytics["charger1"]]["health_status"] in {"WARNING", "RECOVERING", "CRITICAL", "HEALTHY"}
    assert records[seeded_analytics["charger2"]]["health_status"] == "OFFLINE"


def test_offline_charger_detection_by_detail_endpoint(
    seeded_analytics: dict[str, Any], analytics_env: tuple[TestClient, sessionmaker[Session]]
) -> None:
    client, _ = analytics_env
    response = client.get(f"/api/v1/analytics/chargers/{seeded_analytics['charger2']}/health")
    assert response.status_code == 200
    body = response.json()
    assert body["health_status"] == "OFFLINE"
    assert body["overall_health_score"] <= 35.0


def test_availability_calculations_and_summary(
    seeded_analytics: dict[str, Any], analytics_env: tuple[TestClient, sessionmaker[Session]]
) -> None:
    client, _ = analytics_env
    now = seeded_analytics["now"]
    start = (now - timedelta(hours=24)).isoformat()
    end = now.isoformat()

    charger_response = client.get(
        f"/api/v1/analytics/chargers/{seeded_analytics['charger1']}/availability",
        params={"start_time": start, "end_time": end},
    )
    assert charger_response.status_code == 200
    charger_body = charger_response.json()
    assert charger_body["reliable"] is True
    assert charger_body["offline_events"] >= 1
    assert charger_body["uptime_percentage"] > 0

    summary = client.get("/api/v1/analytics/availability/summary", params={"start_time": start, "end_time": end})
    assert summary.status_code == 200
    summary_body = summary.json()
    assert summary_body["charger_count"] == 2
    assert summary_body["reliable_charger_count"] >= 1


def test_fault_analytics_and_date_filtering(
    seeded_analytics: dict[str, Any], analytics_env: tuple[TestClient, sessionmaker[Session]]
) -> None:
    client, _ = analytics_env
    now = seeded_analytics["now"]

    summary = client.get("/api/v1/analytics/faults/summary")
    assert summary.status_code == 200
    summary_body = summary.json()
    assert summary_body["total_faults"] == 3
    assert summary_body["active_faults"] == 1
    assert summary_body["resolved_faults"] == 2
    assert summary_body["fault_recurrence_count"] >= 1

    filtered = client.get(
        "/api/v1/analytics/faults/summary",
        params={
            "start_time": (now - timedelta(hours=2, minutes=15)).isoformat(),
            "end_time": now.isoformat(),
        },
    )
    assert filtered.status_code == 200
    assert filtered.json()["total_faults"] <= summary_body["total_faults"]


def test_fault_duplicate_handling_uses_distinct_records(
    seeded_analytics: dict[str, Any], analytics_env: tuple[TestClient, sessionmaker[Session]]
) -> None:
    client, session_factory = analytics_env
    db = session_factory()
    fault = db.scalar(select(Fault).where(Fault.fault_code == "FT-AN-1"))
    assert fault is not None
    fault.description = "updated description"
    db.commit()
    db.close()

    summary = client.get("/api/v1/analytics/faults/summary")
    assert summary.status_code == 200
    assert summary.json()["total_faults"] == 3


def test_recovery_success_rate_and_duration(seeded_analytics: dict[str, Any], analytics_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = analytics_env

    summary = client.get("/api/v1/analytics/recovery/summary")
    assert summary.status_code == 200
    body = summary.json()
    assert body["total_recovery_attempts"] == 4
    assert body["successful_recoveries"] == 1
    assert body["failed_recoveries"] == 1
    assert body["pending_recoveries"] == 1
    assert body["average_recovery_duration_seconds"] > 0
    assert body["total_retries"] >= 1


def test_telemetry_aggregation_and_trends(seeded_analytics: dict[str, Any], analytics_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = analytics_env

    summary = client.get(f"/api/v1/analytics/telemetry/{seeded_analytics['charger1']}/summary")
    assert summary.status_code == 200
    body = summary.json()
    assert body["telemetry_record_count"] == 2
    assert body["maximum_voltage"] >= body["minimum_voltage"]

    trends = client.get(
        f"/api/v1/analytics/telemetry/{seeded_analytics['charger1']}/trends",
        params={"interval": "hour"},
    )
    assert trends.status_code == 200
    trend_body = trends.json()
    assert trend_body["interval"] == "hour"
    assert len(trend_body["points"]) >= 1


def test_dashboard_summary_accuracy(seeded_analytics: dict[str, Any], analytics_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = analytics_env
    response = client.get("/api/v1/analytics/dashboard")
    assert response.status_code == 200
    body = response.json()
    assert body["total_chargers"] == 2
    assert body["total_faults"] == 3
    assert body["total_recovery_attempts"] == 4


def test_empty_database_behavior(analytics_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, _ = analytics_env
    response = client.get("/api/v1/analytics/dashboard")
    assert response.status_code == 200
    body = response.json()
    assert body["total_chargers"] == 0
    assert body["total_faults"] == 0


def test_invalid_charger_id_and_schema_shape(
    seeded_analytics: dict[str, Any], analytics_env: tuple[TestClient, sessionmaker[Session]]
) -> None:
    client, _ = analytics_env

    missing_health = client.get("/api/v1/analytics/chargers/999999/health")
    assert missing_health.status_code == 404

    missing_telemetry = client.get("/api/v1/analytics/telemetry/999999/summary")
    assert missing_telemetry.status_code == 404

    by_charger = client.get("/api/v1/analytics/recovery/by-charger")
    assert by_charger.status_code == 200
    assert {"items", "total", "page", "page_size", "total_pages"}.issubset(set(by_charger.json().keys()))


def test_historical_status_tracking_created_by_health_service(analytics_env: tuple[TestClient, sessionmaker[Session]]) -> None:
    client, session_factory = analytics_env

    charger_payload = {
        "charger_code": "AN-HIST-1",
        "charger_name": "History Charger",
        "location": "Hyderabad",
        "latitude": 17.385,
        "longitude": 78.4867,
        "charger_type": "AC_FAST",
        "maximum_power_kw": 120.0,
        "status": "OFFLINE",
        "health_score": 95.0,
    }
    created = client.post("/api/v1/chargers", json=charger_payload)
    assert created.status_code == 201
    charger_id = created.json()["id"]

    telemetry_payload = {
        "charger_id": charger_id,
        "voltage": 415.0,
        "current": 80.0,
        "power_kw": 40.0,
        "temperature": 35.0,
        "frequency": 50.0,
        "energy_delivered": 2.0,
        "timestamp": datetime.now(tz=timezone.utc).isoformat(),
    }
    posted = client.post("/api/v1/telemetry", json=telemetry_payload)
    assert posted.status_code == 201

    db = session_factory()
    history_count = int(
        db.scalar(select(func.count()).select_from(ChargerStatusHistory).where(ChargerStatusHistory.charger_id == charger_id))
        or 0
    )
    db.close()

    assert history_count >= 1


def test_all_analytics_endpoints_accessible(
    seeded_analytics: dict[str, Any], analytics_env: tuple[TestClient, sessionmaker[Session]]
) -> None:
    client, _ = analytics_env
    charger_id = seeded_analytics["charger1"]

    routes = [
        ("/api/v1/analytics/dashboard", None),
        ("/api/v1/analytics/chargers/health", None),
        (f"/api/v1/analytics/chargers/{charger_id}/health", None),
        (f"/api/v1/analytics/chargers/{charger_id}/availability", None),
        ("/api/v1/analytics/availability/summary", None),
        ("/api/v1/analytics/faults/summary", None),
        ("/api/v1/analytics/faults/trends", {"interval": "day"}),
        ("/api/v1/analytics/faults/by-charger", None),
        ("/api/v1/analytics/recovery/summary", None),
        ("/api/v1/analytics/recovery/trends", {"interval": "day"}),
        ("/api/v1/analytics/recovery/by-charger", None),
        (f"/api/v1/analytics/telemetry/{charger_id}/summary", None),
        (f"/api/v1/analytics/telemetry/{charger_id}/trends", {"interval": "hour"}),
    ]

    for path, params in routes:
        response = client.get(path, params=params)
        assert response.status_code == 200
