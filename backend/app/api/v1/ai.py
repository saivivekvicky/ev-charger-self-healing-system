"""AI fault detection and model management APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy.orm import sessionmaker

from app.db.database import get_db
from app.schemas.ai import (
    AIAnalysisResponse,
    AIFaultListResponse,
    AIFaultRecordResponse,
    AIModelEvaluationResponse,
    AIModelStatusResponse,
    AITrainResponse,
)
from app.services.ai_fault_detection_service import AIFaultDetectionService, AIDetectionServiceError, MODEL_MANAGER
from app.services.ai_training_service import AITrainingService, get_ai_training_service

router = APIRouter(prefix="/ai", tags=["AI"])


def get_ai_service(db: Annotated[Session, Depends(get_db)]) -> AIFaultDetectionService:
    return AIFaultDetectionService(db)


@router.post("/analyse/{charger_id}", response_model=AIAnalysisResponse, summary="Analyse charger telemetry")
def analyse_charger(
    charger_id: int,
    service: Annotated[AIFaultDetectionService, Depends(get_ai_service)],
) -> AIAnalysisResponse:
    try:
        result = service.analyze_charger(charger_id, persist_faults=True)
        return AIAnalysisResponse(**result)
    except AIDetectionServiceError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/faults", response_model=AIFaultListResponse, summary="Get detected faults")
def get_detected_faults(
    service: Annotated[AIFaultDetectionService, Depends(get_ai_service)],
    charger_id: int | None = None,
    fault_type: str | None = None,
    severity: str | None = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
) -> AIFaultListResponse:
    try:
        payload = service.get_faults(
            charger_id=charger_id,
            fault_type=fault_type,
            severity=severity,
            status=status_filter,
            start_time=start_time,
            end_time=end_time,
            page=page,
            page_size=page_size,
        )
        return AIFaultListResponse(
            items=[AIFaultRecordResponse.model_validate(row) for row in payload["items"]],
            total=payload["total"],
            page=payload["page"],
            page_size=payload["page_size"],
            total_pages=payload["total_pages"],
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/faults/{fault_id}", response_model=AIFaultRecordResponse, summary="Get fault details")
def get_fault_details(
    fault_id: int,
    service: Annotated[AIFaultDetectionService, Depends(get_ai_service)],
) -> AIFaultRecordResponse:
    try:
        fault = service.get_fault_by_id(fault_id)
        return AIFaultRecordResponse.model_validate(fault)
    except AIDetectionServiceError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/model/status", response_model=AIModelStatusResponse, summary="Get model status")
def get_model_status() -> AIModelStatusResponse:
    return AIModelStatusResponse(**MODEL_MANAGER.get_status())


@router.post("/model/train", response_model=AITrainResponse, summary="Train AI model")
async def train_model(
    training_service: Annotated[AITrainingService, Depends(get_ai_training_service)],
    db: Annotated[Session, Depends(get_db)],
) -> AITrainResponse:
    training_service.configure(sessionmaker(bind=db.get_bind(), autoflush=False, autocommit=False, expire_on_commit=False))
    result = await training_service.start_training()
    return AITrainResponse(**result)


@router.get("/model/evaluation", response_model=AIModelEvaluationResponse, summary="Get model evaluation")
def get_model_evaluation() -> AIModelEvaluationResponse:
    payload = MODEL_MANAGER.get_evaluation_metrics()
    return AIModelEvaluationResponse(**payload)
