"""Schemas for recovery execution and verification APIs."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class RecoveryActionResponse(BaseModel):
    id: int
    charger_id: int
    fault_id: int
    action_type: str
    description: str
    attempt_number: int
    retry_count: int
    max_retries: int
    status: str
    started_at: datetime
    completed_at: datetime | None
    verification_result: bool | None
    execution_message: str | None
    error_details: str | None
    trigger_source: str | None
    timeout_seconds: int
    result: str | None

    model_config = ConfigDict(from_attributes=True)


class RecoveryActionListResponse(BaseModel):
    items: list[RecoveryActionResponse]
    total: int


class RecoveryExecutionResponse(BaseModel):
    action: RecoveryActionResponse


class RecoveryVerificationResponse(BaseModel):
    action: RecoveryActionResponse
