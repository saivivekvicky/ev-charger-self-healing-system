"""Schemas for telemetry simulation and fault injection APIs."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class SimulatedFaultType(str, Enum):
    OVERHEATING = "OVERHEATING"
    LOW_VOLTAGE = "LOW_VOLTAGE"
    OVERCURRENT = "OVERCURRENT"
    COMMUNICATION_FAILURE = "COMMUNICATION_FAILURE"
    POWER_FLUCTUATION = "POWER_FLUCTUATION"


class FaultSeverityInput(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class SimulationStartRequest(BaseModel):
    interval_seconds: int = Field(default=5, ge=1, le=3600)
    charger_ids: list[int] | None = Field(default=None)


class SimulationStatusResponse(BaseModel):
    is_running: bool
    simulation_interval_seconds: int
    total_chargers_monitored: int
    total_readings_generated: int
    last_simulation_time: datetime | None


class InjectFaultRequest(BaseModel):
    charger_id: int = Field(..., gt=0)
    fault_type: SimulatedFaultType
    duration_seconds: int = Field(..., ge=1, le=86400)
    severity: FaultSeverityInput = FaultSeverityInput.MEDIUM


class ClearFaultRequest(BaseModel):
    charger_id: int = Field(..., gt=0)


class InjectedFaultResponse(BaseModel):
    charger_id: int
    fault_type: SimulatedFaultType
    severity: FaultSeverityInput
    duration_seconds: int
    started_at: datetime
    expires_at: datetime

    model_config = ConfigDict(from_attributes=True)
