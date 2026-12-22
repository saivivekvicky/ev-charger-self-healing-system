"""Alert management and in-app notification system tests."""

from __future__ import annotations

import json
from collections.abc import Generator
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.main import app
from app.models import AlertCategory, AlertSeverity, AlertStatus, Fault, FaultSeverity, FaultStatus, RecoveryAction, RecoveryStatus
from app.services.ai_fault_detection_service import settings as ai_settings
from app.services.alert_service import AlertService
from app.services.recovery_execution_service import settings as recovery_settings


@pytest.fixture()
def client(sqlite_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db():
        yield sqlite_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def disable_auto_recovery(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(recovery_settings, "RECOVERY_AUTO_TRIGGER_ENABLED", False)
    monkeypatch.setattr(ai_settings, "RECOVERY_AUTO_TRIGGER_ENABLED", False)


def _create_charger(client: TestClient, code: str = "EV-ALT-0001") -> dict[str, object]:
    response = client.post(
        "/api/v1/chargers",
        json={
            "charger_code": code,
            "charger_name": "Alert Test Charger",
            "location": "Hyderabad",
            "latitude": 17.385,
            "longitude": 78.4867,
            "charger_type": "AC_FAST",
            "maximum_power_kw": 120.0,
            "status": "OFFLINE",
            "health_score": 95.0,
        },
    )
    assert response.status_code == 201
    return response.json()


def _post_telemetry(client: TestClient, charger_id: int, **overrides: float) -> None:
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


def test_alert_creation_for_all_categories(sqlite_session: Session) -> None:
    service = AlertService(sqlite_session)
    categories = [
        AlertCategory.CHARGER_OFFLINE,
        AlertCategory.CHARGER_OVERHEATING,
        AlertCategory.LOW_VOLTAGE,
        AlertCategory.OVERCURRENT,
        AlertCategory.COMMUNICATION_FAILURE,
        AlertCategory.POWER_FLUCTUATION,
        AlertCategory.CRITICAL_FAULT,
        AlertCategory.RECOVERY_FAILED,
        AlertCategory.RECOVERY_SUCCESS,
        AlertCategory.SYSTEM_WARNING,
    ]

    for index, category in enumerate(categories, start=1):
        _, created = service.create_alert(
            category=category,
            severity=AlertSeverity.WARNING,
            title=f"Alert {index}",
            description=f"Generated category test for {category.value}",
            dedup_key=f"all-cat-{category.value}",
        )
        assert created is True

    summary = service.get_summary()
    assert summary["total"] == len(categories)


def test_alert_severity_assignment_and_dedup(sqlite_session: Session) -> None:
    service = AlertService(sqlite_session)

    created_alerts = []
    for severity in [AlertSeverity.INFO, AlertSeverity.WARNING, AlertSeverity.CRITICAL]:
        alert, created = service.create_alert(
            category=AlertCategory.SYSTEM_WARNING,
            severity=severity,
            title=f"Severity {severity.value}",
            description="Severity test",
            dedup_key=f"severity-{severity.value}",
        )
        assert created is True
        created_alerts.append(alert)

    duplicate, created_again = service.create_alert(
        category=AlertCategory.SYSTEM_WARNING,
        severity=AlertSeverity.WARNING,
        title="Severity WARNING",
        description="Duplicate test",
        dedup_key="severity-WARNING",
    )

    assert created_again is False
    assert duplicate.id == created_alerts[1].id


def test_new_alert_after_previous_resolution(sqlite_session: Session) -> None:
    service = AlertService(sqlite_session)
    alert_one, created_one = service.create_alert(
        category=AlertCategory.CHARGER_OFFLINE,
        severity=AlertSeverity.CRITICAL,
        title="Offline",
        description="Charger offline",
        dedup_key="offline-1",
    )
    assert created_one is True

    resolved = service.resolve(alert_one.id, resolution_details="Condition cleared")
    assert resolved.status == AlertStatus.RESOLVED

    alert_two, created_two = service.create_alert(
        category=AlertCategory.CHARGER_OFFLINE,
        severity=AlertSeverity.CRITICAL,
        title="Offline",
        description="Charger offline again",
        dedup_key="offline-1",
    )
    assert created_two is True
    assert alert_two.id != alert_one.id


def test_alert_acknowledge_and_resolve_api(client: TestClient, sqlite_session: Session) -> None:
    service = AlertService(sqlite_session)
    alert, _ = service.create_alert(
        category=AlertCategory.SYSTEM_WARNING,
        severity=AlertSeverity.WARNING,
        title="Warning",
        description="Warning state",
        dedup_key="ack-flow",
    )
    sqlite_session.commit()

    ack = client.post(f"/api/v1/alerts/{alert.id}/acknowledge")
    assert ack.status_code == 200
    assert ack.json()["alert"]["status"] == "ACKNOWLEDGED"
    assert ack.json()["alert"]["acknowledged_at"] is not None

    resolve = client.post(f"/api/v1/alerts/{alert.id}/resolve", json={"resolution_details": "Manually validated"})
    assert resolve.status_code == 200
    assert resolve.json()["alert"]["status"] == "RESOLVED"
    assert resolve.json()["alert"]["resolved_at"] is not None


def test_automatic_alert_generation_from_ai_fault_detection(client: TestClient) -> None:
    charger = _create_charger(client, code="EV-ALT-1001")
    _post_telemetry(client, charger["id"], temperature=92.0)

    response = client.get("/api/v1/alerts", params={"category": "CHARGER_OVERHEATING"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] >= 1
    assert any(item["category"] == "CHARGER_OVERHEATING" for item in payload["items"])


def test_recovery_success_alert_after_verification(client: TestClient, sqlite_session: Session) -> None:
    charger = _create_charger(client, code="EV-ALT-2001")
    _post_telemetry(client, charger["id"], voltage=300.0)

    fault = Fault(
        charger_id=charger["id"],
        fault_code="FT-LV-2001",
        fault_type="LOW_VOLTAGE",
        severity=FaultSeverity.HIGH,
        description="Low voltage detected",
        status=FaultStatus.OPEN,
    )
    sqlite_session.add(fault)
    sqlite_session.commit()
    sqlite_session.refresh(fault)

    execute = client.post(f"/api/v1/recovery/execute/{fault.id}")
    assert execute.status_code == 201
    assert execute.json()["action"]["status"] == "SUCCESS"

    alerts = client.get("/api/v1/alerts", params={"category": "RECOVERY_SUCCESS"})
    assert alerts.status_code == 200
    assert alerts.json()["total"] >= 1


def test_recovery_failure_alert_after_retry_exhaustion(client: TestClient, sqlite_session: Session) -> None:
    charger = _create_charger(client, code="EV-ALT-2002")
    _post_telemetry(client, charger["id"], voltage=285.0)

    fault = Fault(
        charger_id=charger["id"],
        fault_code="FT-LV-2002",
        fault_type="LOW_VOLTAGE",
        severity=FaultSeverity.CRITICAL,
        description="Persistent low voltage",
        status=FaultStatus.OPEN,
    )
    sqlite_session.add(fault)
    sqlite_session.flush()

    action = RecoveryAction(
        charger_id=charger["id"],
        fault_id=fault.id,
        action_type="POWER_SUPPLY_STABILIZATION",
        description="Manual verification",
        attempt_number=1,
        retry_count=0,
        max_retries=1,
        status=RecoveryStatus.IN_PROGRESS,
    )
    sqlite_session.add(action)
    sqlite_session.commit()
    sqlite_session.refresh(action)

    verify = client.post(f"/api/v1/recovery/verify/{action.id}")
    assert verify.status_code == 200
    assert verify.json()["action"]["status"] == "FAILED"

    alerts = client.get("/api/v1/alerts", params={"category": "RECOVERY_FAILED"})
    assert alerts.status_code == 200
    assert alerts.json()["total"] >= 1
    assert any(item["severity"] == "CRITICAL" for item in alerts.json()["items"])


def test_notification_read_workflow_and_unread_count(client: TestClient, sqlite_session: Session) -> None:
    service = AlertService(sqlite_session)
    for index in range(3):
        service.create_alert(
            category=AlertCategory.SYSTEM_WARNING,
            severity=AlertSeverity.WARNING,
            title=f"Notification {index}",
            description="Notification test",
            dedup_key=f"notification-{index}",
        )
    sqlite_session.commit()

    unread = client.get("/api/v1/notifications/unread-count")
    assert unread.status_code == 200
    assert unread.json()["unread_count"] == 3

    listing = client.get("/api/v1/notifications")
    first_id = listing.json()["items"][0]["id"]
    read_one = client.post(f"/api/v1/notifications/{first_id}/read")
    assert read_one.status_code == 200
    assert read_one.json()["notification"]["is_read"] is True

    mark_all = client.post("/api/v1/notifications/read-all")
    assert mark_all.status_code == 200
    assert mark_all.json()["updated"] == 2

    unread_after = client.get("/api/v1/notifications/unread-count")
    assert unread_after.status_code == 200
    assert unread_after.json()["unread_count"] == 0


def test_alert_and_notification_pagination_and_filters(client: TestClient, sqlite_session: Session) -> None:
    service = AlertService(sqlite_session)
    for index in range(1, 13):
        service.create_alert(
            category=AlertCategory.SYSTEM_WARNING if index % 2 == 0 else AlertCategory.CRITICAL_FAULT,
            severity=AlertSeverity.WARNING if index % 3 else AlertSeverity.CRITICAL,
            title=f"Page Alert {index}",
            description="Pagination test",
            dedup_key=f"page-alert-{index}",
        )
    sqlite_session.commit()

    alerts_page = client.get("/api/v1/alerts", params={"page": 2, "page_size": 5, "severity": "WARNING"})
    assert alerts_page.status_code == 200
    assert alerts_page.json()["page"] == 2
    assert alerts_page.json()["page_size"] == 5

    notifications_page = client.get("/api/v1/notifications", params={"page": 1, "page_size": 4, "is_read": False})
    assert notifications_page.status_code == 200
    assert notifications_page.json()["page_size"] == 4
    assert notifications_page.json()["total"] >= 1


def test_invalid_ids_and_empty_database_behaviour(client: TestClient) -> None:
    empty_alerts = client.get("/api/v1/alerts")
    assert empty_alerts.status_code == 200
    assert empty_alerts.json()["total"] == 0

    summary = client.get("/api/v1/alerts/summary")
    assert summary.status_code == 200
    assert summary.json()["total"] == 0

    missing_alert = client.get("/api/v1/alerts/999999")
    assert missing_alert.status_code == 404

    missing_ack = client.post("/api/v1/alerts/999999/acknowledge")
    assert missing_ack.status_code == 404

    missing_resolve = client.post("/api/v1/alerts/999999/resolve", json={"resolution_details": "x"})
    assert missing_resolve.status_code == 404

    missing_notification = client.post("/api/v1/notifications/999999/read")
    assert missing_notification.status_code == 404


def test_alert_websocket_connection_and_event_broadcast(client: TestClient, sqlite_session: Session) -> None:
    service = AlertService(sqlite_session)

    with client.websocket_connect("/api/v1/alerts/ws") as websocket:
        service.create_alert(
            category=AlertCategory.SYSTEM_WARNING,
            severity=AlertSeverity.WARNING,
            title="WebSocket alert",
            description="Realtime event test",
            dedup_key="ws-alert",
        )
        sqlite_session.commit()

        first_event = json.loads(websocket.receive_text())
        assert first_event["event"] in {"alert_created", "notification_created"}
