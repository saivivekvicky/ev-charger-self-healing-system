"""Recovery execution and verification APIs."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.recovery import (
    RecoveryActionListResponse,
    RecoveryActionResponse,
    RecoveryExecutionResponse,
    RecoveryVerificationResponse,
)
from app.services.recovery_execution_service import (
    RecoveryActionNotFoundError,
    RecoveryConflictError,
    RecoveryExecutionService,
    RecoveryFaultNotFoundError,
    RecoveryRetryLimitError,
    RecoveryServiceError,
    RecoveryUnsupportedFaultError,
)

router = APIRouter(prefix="/recovery", tags=["Recovery"])


def get_recovery_service(db: Annotated[Session, Depends(get_db)]) -> RecoveryExecutionService:
    return RecoveryExecutionService(db)


@router.post(
    "/execute/{fault_id}",
    response_model=RecoveryExecutionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Execute automated recovery for a fault",
)
def execute_recovery(
    fault_id: int,
    service: Annotated[RecoveryExecutionService, Depends(get_recovery_service)],
) -> RecoveryExecutionResponse:
    try:
        action = service.execute_recovery_for_fault(fault_id, trigger_source="MANUAL")
        return RecoveryExecutionResponse(action=RecoveryActionResponse.model_validate(action))
    except RecoveryFaultNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RecoveryActionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RecoveryRetryLimitError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except RecoveryConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except RecoveryUnsupportedFaultError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RecoveryServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/actions", response_model=RecoveryActionListResponse, summary="List recovery actions")
def list_recovery_actions(
    service: Annotated[RecoveryExecutionService, Depends(get_recovery_service)],
    charger_id: int | None = None,
    fault_id: int | None = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
) -> RecoveryActionListResponse:
    try:
        actions = service.list_actions(charger_id=charger_id, fault_id=fault_id, status=status_filter)
        return RecoveryActionListResponse(
            items=[RecoveryActionResponse.model_validate(action) for action in actions],
            total=len(actions),
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/actions/{action_id}", response_model=RecoveryActionResponse, summary="Get recovery action details")
def get_recovery_action(
    action_id: int,
    service: Annotated[RecoveryExecutionService, Depends(get_recovery_service)],
) -> RecoveryActionResponse:
    try:
        action = service.get_action_by_id(action_id)
        return RecoveryActionResponse.model_validate(action)
    except RecoveryActionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/verify/{action_id}", response_model=RecoveryVerificationResponse, summary="Verify recovery result")
def verify_recovery_action(
    action_id: int,
    service: Annotated[RecoveryExecutionService, Depends(get_recovery_service)],
) -> RecoveryVerificationResponse:
    try:
        action = service.verify_action(action_id)
        return RecoveryVerificationResponse(action=RecoveryActionResponse.model_validate(action))
    except RecoveryActionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RecoveryFaultNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RecoveryServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get(
    "/charger/{charger_id}/history",
    response_model=RecoveryActionListResponse,
    summary="Get recovery history for a charger",
)
def get_charger_recovery_history(
    charger_id: int,
    service: Annotated[RecoveryExecutionService, Depends(get_recovery_service)],
) -> RecoveryActionListResponse:
    try:
        actions = service.get_charger_history(charger_id)
        return RecoveryActionListResponse(
            items=[RecoveryActionResponse.model_validate(action) for action in actions],
            total=len(actions),
        )
    except RecoveryServiceError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
