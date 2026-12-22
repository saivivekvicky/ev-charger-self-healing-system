"""API tests for charger management endpoints."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.main import app
from app.models import Charger, ChargerStatus, Telemetry


def _payload(code: str, name: str = "Alpha Charger") -> dict[str, object]:
    return {
        "charger_code": code,
        "charger_name": name,
        "location": "Bengaluru",
        "latitude": 12.9716,
        "longitude": 77.5946,
        "charger_type": "DC_FAST",
        "maximum_power_kw": 120.0,
        "status": "OFFLINE",
        "health_score": 95.0,
    }


@pytest.fixture()
def client(sqlite_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db():
        yield sqlite_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_register_new_charger(client: TestClient) -> None:
    response = client.post("/api/v1/chargers", json=_payload("EV-CH-0001"))

    assert response.status_code == 201
    body = response.json()
    assert body["charger_code"] == "EV-CH-0001"
    assert body["charger_name"] == "Alpha Charger"


def test_register_duplicate_charger_code(client: TestClient) -> None:
    client.post("/api/v1/chargers", json=_payload("EV-CH-0002"))
    response = client.post("/api/v1/chargers", json=_payload("EV-CH-0002", "Beta Charger"))

    assert response.status_code == 400
    assert "already exists" in response.json()["detail"]


def test_retrieve_all_chargers(client: TestClient) -> None:
    client.post("/api/v1/chargers", json=_payload("EV-CH-0003", "Gamma"))
    client.post("/api/v1/chargers", json=_payload("EV-CH-0004", "Delta"))

    response = client.get("/api/v1/chargers")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert len(body["items"]) == 2


def test_retrieve_charger_by_id(client: TestClient) -> None:
    created = client.post("/api/v1/chargers", json=_payload("EV-CH-0005")).json()
    response = client.get(f"/api/v1/chargers/{created['id']}")

    assert response.status_code == 200
    assert response.json()["charger_code"] == "EV-CH-0005"


def test_retrieve_charger_by_code(client: TestClient) -> None:
    client.post("/api/v1/chargers", json=_payload("EV-CH-0006"))
    response = client.get("/api/v1/chargers/code/EV-CH-0006")

    assert response.status_code == 200
    assert response.json()["charger_name"] == "Alpha Charger"


def test_retrieve_nonexistent_charger(client: TestClient) -> None:
    response = client.get("/api/v1/chargers/9999")

    assert response.status_code == 404


def test_update_charger_details(client: TestClient) -> None:
    created = client.post("/api/v1/chargers", json=_payload("EV-CH-0007")).json()
    update_payload = {
        "charger_name": "Updated Charger",
        "location": "Chennai",
        "latitude": 13.0827,
        "longitude": 80.2707,
        "charger_type": "AC_FAST",
        "maximum_power_kw": 95.0,
    }

    response = client.put(f"/api/v1/chargers/{created['id']}", json=update_payload)

    assert response.status_code == 200
    body = response.json()
    assert body["charger_name"] == "Updated Charger"
    assert body["location"] == "Chennai"
    assert body["maximum_power_kw"] == 95.0


def test_update_nonexistent_charger(client: TestClient) -> None:
    response = client.put("/api/v1/chargers/4321", json={"charger_name": "X"})

    assert response.status_code == 404


def test_delete_charger_without_dependencies(client: TestClient) -> None:
    created = client.post("/api/v1/chargers", json=_payload("EV-CH-0008")).json()

    response = client.delete(f"/api/v1/chargers/{created['id']}")
    get_response = client.get(f"/api/v1/chargers/{created['id']}")

    assert response.status_code == 204
    assert get_response.status_code == 404


def test_prevent_delete_when_telemetry_exists(client: TestClient, sqlite_session: Session) -> None:
    created = client.post("/api/v1/chargers", json=_payload("EV-CH-0009")).json()
    telemetry = Telemetry(
        charger_id=created["id"],
        voltage=415.0,
        current=110.0,
        power_kw=45.0,
        temperature=33.5,
        frequency=50.0,
        energy_delivered=210.0,
    )
    sqlite_session.add(telemetry)
    sqlite_session.commit()

    response = client.delete(f"/api/v1/chargers/{created['id']}")

    assert response.status_code == 409


def test_filter_chargers_by_status(client: TestClient) -> None:
    client.post("/api/v1/chargers", json={**_payload("EV-CH-0010"), "status": "ONLINE"})
    client.post("/api/v1/chargers", json={**_payload("EV-CH-0011"), "status": "OFFLINE"})

    response = client.get("/api/v1/chargers", params={"status": "ONLINE"})

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["status"] == "ONLINE"


def test_filter_chargers_by_location(client: TestClient) -> None:
    client.post("/api/v1/chargers", json={**_payload("EV-CH-0012"), "location": "Mumbai"})
    client.post("/api/v1/chargers", json={**_payload("EV-CH-0013"), "location": "Bengaluru"})

    response = client.get("/api/v1/chargers", params={"location": "mum"})

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["location"] == "Mumbai"


def test_search_chargers_by_name_or_code(client: TestClient) -> None:
    client.post("/api/v1/chargers", json=_payload("EV-UNIQUE-001", "Skyline Charger"))
    client.post("/api/v1/chargers", json=_payload("EV-UNIQUE-002", "Harbor Charger"))

    by_name = client.get("/api/v1/chargers", params={"search": "Skyline"})
    by_code = client.get("/api/v1/chargers", params={"search": "UNIQUE-002"})

    assert by_name.status_code == 200
    assert by_name.json()["total"] == 1
    assert by_code.status_code == 200
    assert by_code.json()["total"] == 1


def test_pagination(client: TestClient) -> None:
    for index in range(1, 16):
        client.post("/api/v1/chargers", json=_payload(f"EV-PAGE-{index:03d}", f"Page Charger {index}"))

    response = client.get("/api/v1/chargers", params={"page": 2, "page_size": 5, "sort_by": "charger_code", "sort_order": "asc"})

    assert response.status_code == 200
    body = response.json()
    assert body["page"] == 2
    assert body["page_size"] == 5
    assert body["total"] == 15
    assert body["total_pages"] == 3
    assert len(body["items"]) == 5


def test_retrieve_charger_statistics(client: TestClient) -> None:
    test_data = [
        ("EV-ST-001", ChargerStatus.ONLINE, 90.0),
        ("EV-ST-002", ChargerStatus.OFFLINE, 60.0),
        ("EV-ST-003", ChargerStatus.WARNING, 70.0),
        ("EV-ST-004", ChargerStatus.FAULTY, 40.0),
        ("EV-ST-005", ChargerStatus.RECOVERING, 80.0),
    ]

    for code, status, health in test_data:
        payload = _payload(code)
        payload["status"] = status.value
        payload["health_score"] = health
        client.post("/api/v1/chargers", json=payload)

    response = client.get("/api/v1/chargers/statistics")

    assert response.status_code == 200
    body = response.json()
    assert body["total_chargers"] == 5
    assert body["online_chargers"] == 1
    assert body["offline_chargers"] == 1
    assert body["warning_chargers"] == 1
    assert body["faulty_chargers"] == 1
    assert body["recovering_chargers"] == 1
    assert body["average_health_score"] == 68.0


def test_validate_invalid_latitude_and_longitude(client: TestClient) -> None:
    invalid_lat = _payload("EV-INV-001")
    invalid_lat["latitude"] = 120.0
    invalid_lng = _payload("EV-INV-002")
    invalid_lng["longitude"] = 220.0

    lat_response = client.post("/api/v1/chargers", json=invalid_lat)
    lng_response = client.post("/api/v1/chargers", json=invalid_lng)

    assert lat_response.status_code == 422
    assert lng_response.status_code == 422


def test_validate_invalid_maximum_power(client: TestClient) -> None:
    invalid_payload = _payload("EV-INV-003")
    invalid_payload["maximum_power_kw"] = 0

    response = client.post("/api/v1/chargers", json=invalid_payload)

    assert response.status_code == 422
