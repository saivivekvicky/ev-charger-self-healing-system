"""Telemetry monitoring APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.telemetry import (
    TelemetryCreate,
    TelemetryHistoryResponse,
    TelemetryLatestResponse,
    TelemetryListResponse,
    TelemetryResponse,
    TelemetryStatisticsResponse,
)
from app.services.telemetry_service import (
    TelemetryChargerNotFoundError,
    TelemetryService,
    TelemetryServiceError,
    TelemetryValidationError,
)

router = APIRouter(prefix="/telemetry", tags=["Telemetry"])


def get_telemetry_service(db: Annotated[Session, Depends(get_db)]) -> TelemetryService:
    return TelemetryService(db)


@router.post(
    "",
    response_model=TelemetryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit telemetry",
    description="Persist one telemetry reading for a charger and trigger health evaluation.",
)
def submit_telemetry(
    payload: TelemetryCreate,
    service: Annotated[TelemetryService, Depends(get_telemetry_service)],
) -> TelemetryResponse:
    try:
        telemetry = service.create_telemetry(payload)
        return TelemetryResponse.model_validate(telemetry)
    except TelemetryChargerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except TelemetryValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except TelemetryServiceError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


@router.get(
    "/charger/{charger_id}",
    response_model=TelemetryListResponse,
    summary="Get charger telemetry",
    description="Retrieve paginated telemetry history for a charger with optional time-range filters.",
)
def get_charger_telemetry(
    charger_id: int,
    service: Annotated[TelemetryService, Depends(get_telemetry_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=500)] = 50,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> TelemetryListResponse:
    try:
        result = service.get_charger_telemetry(
            charger_id,
            page=page,
            page_size=page_size,
            start_time=start_time,
            end_time=end_time,
        )
        return TelemetryListResponse(
            items=[TelemetryResponse.model_validate(item) for item in result["items"]],
            total=result["total"],
            page=result["page"],
            page_size=result["page_size"],
            total_pages=result["total_pages"],
        )
    except TelemetryChargerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/charger/{charger_id}/latest",
    response_model=TelemetryLatestResponse,
    summary="Get latest telemetry",
    description="Retrieve the latest telemetry record for a charger.",
)
def get_latest_telemetry(
    charger_id: int,
    service: Annotated[TelemetryService, Depends(get_telemetry_service)],
) -> TelemetryLatestResponse:
    try:
        latest = service.get_latest_telemetry(charger_id)
        return TelemetryLatestResponse(
            charger_id=charger_id,
            latest=TelemetryResponse.model_validate(latest) if latest else None,
        )
    except TelemetryChargerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/charger/{charger_id}/statistics",
    response_model=TelemetryStatisticsResponse,
    summary="Get telemetry statistics",
    description="Compute telemetry statistics directly from persisted PostgreSQL records.",
)
def get_telemetry_statistics(
    charger_id: int,
    service: Annotated[TelemetryService, Depends(get_telemetry_service)],
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> TelemetryStatisticsResponse:
    try:
        stats = service.get_telemetry_statistics(charger_id, start_time=start_time, end_time=end_time)
        return TelemetryStatisticsResponse(**stats)
    except TelemetryChargerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/charger/{charger_id}/history",
    response_model=TelemetryHistoryResponse,
    summary="Get telemetry history",
    description="Return time-range telemetry history with optional interval aggregation.",
)
def get_telemetry_history(
    charger_id: int,
    service: Annotated[TelemetryService, Depends(get_telemetry_service)],
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    interval_minutes: Annotated[int | None, Query(ge=1, le=1440)] = None,
) -> TelemetryHistoryResponse:
    try:
        payload = service.get_telemetry_history(
            charger_id,
            start_time=start_time,
            end_time=end_time,
            interval_minutes=interval_minutes,
        )
        return TelemetryHistoryResponse(**payload)
    except TelemetryChargerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
