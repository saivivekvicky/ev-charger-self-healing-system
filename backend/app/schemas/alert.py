"""Schemas for alert management APIs."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AlertResponse(BaseModel):
    id: int
    charger_id: int | None
    fault_id: int | None
    recovery_action_id: int | None
    category: str
    severity: str
    title: str
    description: str
    status: str
    created_at: datetime
    updated_at: datetime
    acknowledged_at: datetime | None
    resolved_at: datetime | None
    resolution_details: str | None
    metadata: dict | None = Field(default=None, alias="alert_metadata")

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class AlertListResponse(BaseModel):
    items: list[AlertResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class AlertSeveritySummary(BaseModel):
    INFO: int
    WARNING: int
    CRITICAL: int


class AlertSummaryResponse(BaseModel):
    total: int
    active: int
    acknowledged: int
    resolved: int
    severity: AlertSeveritySummary


class AlertAcknowledgeResponse(BaseModel):
    alert: AlertResponse


class AlertResolveRequest(BaseModel):
    resolution_details: str | None = None


class AlertResolveResponse(BaseModel):
    alert: AlertResponse
