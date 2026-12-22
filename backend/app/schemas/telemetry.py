"""Pydantic schemas for telemetry APIs."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator
from datetime import timezone


class TelemetryCreate(BaseModel):
    charger_id: int = Field(..., gt=0, examples=[1])
    voltage: float = Field(..., gt=0, examples=[410.5])
    current: float = Field(..., ge=0, examples=[98.2])
    power_kw: float = Field(..., ge=0, examples=[40.3])
    temperature: float = Field(..., ge=-50, le=150, examples=[35.6])
    frequency: float = Field(..., gt=0, examples=[50.0])
    energy_delivered: float = Field(..., ge=0, examples=[1250.4])
    timestamp: datetime = Field(..., examples=["2026-12-18T12:00:00Z"])

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "charger_id": 1,
                "voltage": 410.5,
                "current": 98.2,
                "power_kw": 40.3,
                "temperature": 35.6,
                "frequency": 50.0,
                "energy_delivered": 1250.4,
                "timestamp": "2026-12-18T12:00:00Z",
            }
        }
    )


class TelemetryResponse(BaseModel):
    id: int
    charger_id: int
    voltage: float
    current: float
    power_kw: float
    temperature: float
    frequency: float
    energy_delivered: float
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)

    @field_validator("timestamp", mode="before")
    @classmethod
    def ensure_utc_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class TelemetryListResponse(BaseModel):
    items: list[TelemetryResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class TelemetryLatestResponse(BaseModel):
    charger_id: int
    latest: TelemetryResponse | None


class TelemetryStatisticsResponse(BaseModel):
    average_voltage: float
    average_current: float
    average_power: float
    average_temperature: float
    maximum_temperature: float
    minimum_voltage: float
    maximum_voltage: float
    total_energy_delivered: float
    total_records: int


class TelemetryHistoryPoint(BaseModel):
    timestamp: datetime
    average_voltage: float
    average_current: float
    average_power: float
    average_temperature: float
    total_energy_delivered: float
    records: int


class TelemetryHistoryResponse(BaseModel):
    charger_id: int
    start_time: datetime | None
    end_time: datetime | None
    interval_minutes: int | None
    points: list[TelemetryHistoryPoint]
