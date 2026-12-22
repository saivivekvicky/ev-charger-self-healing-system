"""Alert management APIs and realtime updates endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models import AlertCategory, AlertSeverity, AlertStatus
from app.schemas.alert import (
    AlertAcknowledgeResponse,
    AlertListResponse,
    AlertResolveRequest,
    AlertResolveResponse,
    AlertResponse,
    AlertSummaryResponse,
)
from app.services.alert_service import AlertNotFoundError, AlertService, AlertServiceError
from app.services.realtime_event_service import get_realtime_event_service

router = APIRouter(prefix="/alerts", tags=["Alerts"])


def get_alert_service(db: Annotated[Session, Depends(get_db)]) -> AlertService:
    return AlertService(db)


@router.get("", response_model=AlertListResponse, summary="List alerts")
def list_alerts(
    service: Annotated[AlertService, Depends(get_alert_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
    charger_id: int | None = None,
    severity: AlertSeverity | None = None,
    category: AlertCategory | None = None,
    status_filter: Annotated[AlertStatus | None, Query(alias="status")] = None,
) -> AlertListResponse:
    payload = service.list_alerts(
        page=page,
        page_size=page_size,
        charger_id=charger_id,
        severity=severity,
        category=category,
        status_filter=status_filter,
    )
    return AlertListResponse(
        items=[AlertResponse.model_validate(item) for item in payload["items"]],
        total=payload["total"],
        page=payload["page"],
        page_size=payload["page_size"],
        total_pages=payload["total_pages"],
    )


@router.get("/summary", response_model=AlertSummaryResponse, summary="Get alert summary")
def get_alert_summary(service: Annotated[AlertService, Depends(get_alert_service)]) -> AlertSummaryResponse:
    return AlertSummaryResponse(**service.get_summary())


@router.get("/{alert_id}", response_model=AlertResponse, summary="Get alert details")
def get_alert(alert_id: int, service: Annotated[AlertService, Depends(get_alert_service)]) -> AlertResponse:
    try:
        alert = service.get_alert(alert_id)
        return AlertResponse.model_validate(alert)
    except AlertNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{alert_id}/acknowledge", response_model=AlertAcknowledgeResponse, summary="Acknowledge an alert")
def acknowledge_alert(
    alert_id: int,
    service: Annotated[AlertService, Depends(get_alert_service)],
) -> AlertAcknowledgeResponse:
    try:
        alert = service.acknowledge(alert_id)
        return AlertAcknowledgeResponse(alert=AlertResponse.model_validate(alert))
    except AlertNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AlertServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/{alert_id}/resolve", response_model=AlertResolveResponse, summary="Resolve an alert")
def resolve_alert(
    alert_id: int,
    payload: AlertResolveRequest,
    service: Annotated[AlertService, Depends(get_alert_service)],
) -> AlertResolveResponse:
    try:
        alert = service.resolve(alert_id, resolution_details=payload.resolution_details)
        return AlertResolveResponse(alert=AlertResponse.model_validate(alert))
    except AlertNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AlertServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/charger/{charger_id}/history", response_model=AlertListResponse, summary="Get charger alert history")
def get_charger_alert_history(
    charger_id: int,
    service: Annotated[AlertService, Depends(get_alert_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> AlertListResponse:
    try:
        payload = service.get_charger_history(charger_id, page=page, page_size=page_size)
        return AlertListResponse(
            items=[AlertResponse.model_validate(item) for item in payload["items"]],
            total=payload["total"],
            page=payload["page"],
            page_size=payload["page_size"],
            total_pages=payload["total_pages"],
        )
    except AlertServiceError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.websocket("/ws")
async def alerts_websocket(websocket: WebSocket) -> None:
    realtime = get_realtime_event_service()
    await realtime.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await realtime.disconnect(websocket)
    except Exception:
        await realtime.disconnect(websocket)
