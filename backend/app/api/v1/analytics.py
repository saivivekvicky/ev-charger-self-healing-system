"""Monitoring and analytics APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.analytics import (
    AvailabilitySummaryResponse,
    ChargerAvailabilityResponse,
    ChargerHealthListResponse,
    ChargerHealthRecordResponse,
    DashboardSummaryResponse,
    FaultByChargerResponse,
    FaultSummaryResponse,
    FaultTrendResponse,
    RecoveryByChargerResponse,
    RecoverySummaryResponse,
    RecoveryTrendResponse,
    TelemetrySummaryResponse,
    TelemetryTrendResponse,
)
from app.services.analytics_service import AnalyticsNotFoundError, AnalyticsService, AnalyticsServiceError, AnalyticsValidationError

router = APIRouter(prefix="/analytics", tags=["Analytics"])


def get_analytics_service(db: Annotated[Session, Depends(get_db)]) -> AnalyticsService:
    return AnalyticsService(db)


@router.get("/dashboard", response_model=DashboardSummaryResponse, summary="Get system-wide dashboard summary")
def get_dashboard_summary(
    service: Annotated[AnalyticsService, Depends(get_analytics_service)],
) -> DashboardSummaryResponse:
    return DashboardSummaryResponse(**service.get_dashboard_summary())


@router.get("/chargers/health", response_model=ChargerHealthListResponse, summary="Get charger health list")
def get_chargers_health(
    service: Annotated[AnalyticsService, Depends(get_analytics_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=500)] = 50,
) -> ChargerHealthListResponse:
    payload = service.get_charger_health_list(page=page, page_size=page_size)
    return ChargerHealthListResponse(**payload)


@router.get("/chargers/{charger_id}/health", response_model=ChargerHealthRecordResponse, summary="Get charger health")
def get_charger_health(
    charger_id: int,
    service: Annotated[AnalyticsService, Depends(get_analytics_service)],
) -> ChargerHealthRecordResponse:
    try:
        return ChargerHealthRecordResponse(**service.get_charger_health(charger_id))
    except AnalyticsNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/chargers/{charger_id}/availability",
    response_model=ChargerAvailabilityResponse,
    summary="Get charger uptime and downtime analytics",
)
def get_charger_availability(
    charger_id: int,
    service: Annotated[AnalyticsService, Depends(get_analytics_service)],
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> ChargerAvailabilityResponse:
    try:
        payload = service.get_charger_availability(charger_id, start_time=start_time, end_time=end_time)
        return ChargerAvailabilityResponse(**payload)
    except AnalyticsNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AnalyticsValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/availability/summary", response_model=AvailabilitySummaryResponse, summary="Get fleet availability summary")
def get_availability_summary(
    service: Annotated[AnalyticsService, Depends(get_analytics_service)],
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> AvailabilitySummaryResponse:
    try:
        payload = service.get_availability_summary(start_time=start_time, end_time=end_time)
        return AvailabilitySummaryResponse(**payload)
    except AnalyticsValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/faults/summary", response_model=FaultSummaryResponse, summary="Get fault analytics summary")
def get_fault_summary(
    service: Annotated[AnalyticsService, Depends(get_analytics_service)],
    charger_id: int | None = None,
    fault_type: str | None = None,
    severity: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> FaultSummaryResponse:
    try:
        payload = service.get_fault_summary(
            charger_id=charger_id,
            fault_type=fault_type,
            severity=severity,
            start_time=start_time,
            end_time=end_time,
        )
        return FaultSummaryResponse(**payload)
    except AnalyticsValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/faults/trends", response_model=FaultTrendResponse, summary="Get fault frequency trends")
def get_fault_trends(
    service: Annotated[AnalyticsService, Depends(get_analytics_service)],
    interval: Annotated[str, Query(pattern="^(hour|day)$")] = "day",
    charger_id: int | None = None,
    fault_type: str | None = None,
    severity: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> FaultTrendResponse:
    try:
        payload = service.get_fault_trends(
            charger_id=charger_id,
            fault_type=fault_type,
            severity=severity,
            start_time=start_time,
            end_time=end_time,
            interval=interval,
        )
        return FaultTrendResponse(**payload)
    except AnalyticsValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/faults/by-charger", response_model=FaultByChargerResponse, summary="Get fault counts by charger")
def get_faults_by_charger(
    service: Annotated[AnalyticsService, Depends(get_analytics_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
    charger_id: int | None = None,
    fault_type: str | None = None,
    severity: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> FaultByChargerResponse:
    try:
        payload = service.get_faults_by_charger(
            charger_id=charger_id,
            fault_type=fault_type,
            severity=severity,
            start_time=start_time,
            end_time=end_time,
            page=page,
            page_size=page_size,
        )
        return FaultByChargerResponse(**payload)
    except AnalyticsValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/recovery/summary", response_model=RecoverySummaryResponse, summary="Get recovery analytics summary")
def get_recovery_summary(
    service: Annotated[AnalyticsService, Depends(get_analytics_service)],
    charger_id: int | None = None,
    fault_type: str | None = None,
    severity: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> RecoverySummaryResponse:
    try:
        payload = service.get_recovery_summary(
            charger_id=charger_id,
            fault_type=fault_type,
            severity=severity,
            start_time=start_time,
            end_time=end_time,
        )
        return RecoverySummaryResponse(**payload)
    except AnalyticsValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/recovery/trends", response_model=RecoveryTrendResponse, summary="Get recovery trends")
def get_recovery_trends(
    service: Annotated[AnalyticsService, Depends(get_analytics_service)],
    interval: Annotated[str, Query(pattern="^(hour|day)$")] = "day",
    charger_id: int | None = None,
    fault_type: str | None = None,
    severity: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> RecoveryTrendResponse:
    try:
        payload = service.get_recovery_trends(
            charger_id=charger_id,
            fault_type=fault_type,
            severity=severity,
            start_time=start_time,
            end_time=end_time,
            interval=interval,
        )
        return RecoveryTrendResponse(**payload)
    except AnalyticsValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/recovery/by-charger", response_model=RecoveryByChargerResponse, summary="Get recovery performance by charger")
def get_recovery_by_charger(
    service: Annotated[AnalyticsService, Depends(get_analytics_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
    charger_id: int | None = None,
    fault_type: str | None = None,
    severity: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> RecoveryByChargerResponse:
    try:
        payload = service.get_recovery_by_charger(
            charger_id=charger_id,
            fault_type=fault_type,
            severity=severity,
            start_time=start_time,
            end_time=end_time,
            page=page,
            page_size=page_size,
        )
        return RecoveryByChargerResponse(**payload)
    except AnalyticsValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get(
    "/telemetry/{charger_id}/summary",
    response_model=TelemetrySummaryResponse,
    summary="Get telemetry summary for charger",
)
def get_telemetry_summary(
    charger_id: int,
    service: Annotated[AnalyticsService, Depends(get_analytics_service)],
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> TelemetrySummaryResponse:
    try:
        payload = service.get_telemetry_summary(charger_id=charger_id, start_time=start_time, end_time=end_time)
        return TelemetrySummaryResponse(**payload)
    except AnalyticsNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/telemetry/{charger_id}/trends",
    response_model=TelemetryTrendResponse,
    summary="Get telemetry trends for charger",
)
def get_telemetry_trends(
    charger_id: int,
    service: Annotated[AnalyticsService, Depends(get_analytics_service)],
    interval: Annotated[str, Query(pattern="^(hour|day)$")] = "hour",
    start_time: datetime | None = None,
    end_time: datetime | None = None,
) -> TelemetryTrendResponse:
    try:
        payload = service.get_telemetry_trends(
            charger_id=charger_id,
            start_time=start_time,
            end_time=end_time,
            interval=interval,
        )
        return TelemetryTrendResponse(**payload)
    except AnalyticsNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AnalyticsValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except AnalyticsServiceError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc
