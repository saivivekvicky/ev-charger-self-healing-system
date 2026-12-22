"""Schemas for AI fault detection and model management APIs."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AIDetectedFault(BaseModel):
    fault_id: int | None = None
    fault_type: str
    severity: str
    confidence_score: float
    description: str
    affected_parameters: list[str]
    recommended_actions: list[str]


class AIAnalysisResponse(BaseModel):
    charger_id: int
    anomaly_detected: bool
    detected_faults: list[AIDetectedFault]
    severity: str | None
    confidence_score: float
    diagnostic_summary: str
    recommended_actions: list[str]
    analysis_timestamp: datetime


class AIFaultRecordResponse(BaseModel):
    id: int
    charger_id: int
    fault_code: str
    fault_type: str
    severity: str
    description: str
    status: str
    detected_at: datetime
    resolved_at: datetime | None
    confidence_score: float | None = None
    affected_parameters: list[str] | None = None
    diagnostic_details: dict[str, object] | None = None
    detection_source: str | None = None
    model_version: str | None = None

    model_config = ConfigDict(from_attributes=True)


class AIFaultListResponse(BaseModel):
    items: list[AIFaultRecordResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class AIModelStatusResponse(BaseModel):
    model_loaded: bool
    model_name: str
    model_version: str
    training_status: str
    last_trained_at: str | None
    training_dataset_size: int
    supported_features: list[str]
    model_status: str


class AIModelEvaluationResponse(BaseModel):
    available: bool
    precision: float | None = None
    recall: float | None = None
    f1_score: float | None = None
    confusion_matrix: list[list[int]] | None = None
    dataset_size: int | None = None
    evaluation_timestamp: str | None = None
    reason: str | None = None
    limitations: str | None = None


class AITrainResponse(BaseModel):
    started: bool
    training_status: str
    detail: str
