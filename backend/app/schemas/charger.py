"""Pydantic schemas for charger management APIs."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.charger import ChargerStatus


class ChargerCreate(BaseModel):
    charger_code: str = Field(..., min_length=1, max_length=64, examples=["EV-CH-0001"])
    charger_name: str = Field(..., min_length=1, max_length=128, examples=["Main Plaza Charger"])
    location: str = Field(..., min_length=1, max_length=255, examples=["Bengaluru Hub A"])
    latitude: float = Field(..., ge=-90, le=90, examples=[12.9716])
    longitude: float = Field(..., ge=-180, le=180, examples=[77.5946])
    charger_type: str = Field(..., min_length=1, max_length=64, examples=["DC_FAST"])
    maximum_power_kw: float = Field(..., gt=0, examples=[120.0])
    status: ChargerStatus = Field(default=ChargerStatus.OFFLINE)
    health_score: float = Field(default=100.0, ge=0, le=100)

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "charger_code": "EV-CH-0001",
                "charger_name": "Main Plaza Charger",
                "location": "Bengaluru Hub A",
                "latitude": 12.9716,
                "longitude": 77.5946,
                "charger_type": "DC_FAST",
                "maximum_power_kw": 120.0,
                "status": "OFFLINE",
                "health_score": 100.0,
            }
        }
    )


class ChargerUpdate(BaseModel):
    charger_name: str | None = Field(default=None, min_length=1, max_length=128)
    location: str | None = Field(default=None, min_length=1, max_length=255)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    charger_type: str | None = Field(default=None, min_length=1, max_length=64)
    maximum_power_kw: float | None = Field(default=None, gt=0)

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "charger_name": "Main Plaza Charger v2",
                "location": "Bengaluru Hub B",
                "latitude": 12.9721,
                "longitude": 77.5959,
                "charger_type": "AC_FAST",
                "maximum_power_kw": 90.0,
            }
        }
    )


class ChargerResponse(BaseModel):
    id: int
    charger_code: str
    charger_name: str
    location: str
    latitude: float
    longitude: float
    charger_type: str
    maximum_power_kw: float
    status: ChargerStatus
    health_score: float
    last_heartbeat: datetime
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ChargerListResponse(BaseModel):
    items: list[ChargerResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ChargerStatisticsResponse(BaseModel):
    total_chargers: int
    online_chargers: int
    offline_chargers: int
    warning_chargers: int
    faulty_chargers: int
    recovering_chargers: int
    average_health_score: float
