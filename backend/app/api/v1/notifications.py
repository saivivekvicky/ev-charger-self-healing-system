"""Notification management APIs."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.notification import (
    NotificationListResponse,
    NotificationReadAllResponse,
    NotificationReadResponse,
    NotificationResponse,
    NotificationUnreadCountResponse,
)
from app.services.notification_service import NotificationNotFoundError, NotificationService, NotificationServiceError

router = APIRouter(prefix="/notifications", tags=["Notifications"])


def get_notification_service(db: Annotated[Session, Depends(get_db)]) -> NotificationService:
    return NotificationService(db)


@router.get("", response_model=NotificationListResponse, summary="List notifications")
def list_notifications(
    service: Annotated[NotificationService, Depends(get_notification_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
    is_read: bool | None = None,
) -> NotificationListResponse:
    payload = service.list_notifications(page=page, page_size=page_size, is_read=is_read)
    return NotificationListResponse(
        items=[NotificationResponse.model_validate(item) for item in payload["items"]],
        total=payload["total"],
        page=payload["page"],
        page_size=payload["page_size"],
        total_pages=payload["total_pages"],
    )


@router.get("/unread-count", response_model=NotificationUnreadCountResponse, summary="Get unread notification count")
def unread_count(service: Annotated[NotificationService, Depends(get_notification_service)]) -> NotificationUnreadCountResponse:
    return NotificationUnreadCountResponse(unread_count=service.get_unread_count())


@router.post("/{notification_id}/read", response_model=NotificationReadResponse, summary="Mark notification as read")
def mark_notification_read(
    notification_id: int,
    service: Annotated[NotificationService, Depends(get_notification_service)],
) -> NotificationReadResponse:
    try:
        notification = service.mark_read(notification_id)
        return NotificationReadResponse(notification=NotificationResponse.model_validate(notification))
    except NotificationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except NotificationServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/read-all", response_model=NotificationReadAllResponse, summary="Mark all notifications as read")
def mark_all_notifications_read(
    service: Annotated[NotificationService, Depends(get_notification_service)],
) -> NotificationReadAllResponse:
    try:
        return NotificationReadAllResponse(updated=service.mark_all_read())
    except NotificationServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/history", response_model=NotificationListResponse, summary="Get notification history")
def get_notification_history(
    service: Annotated[NotificationService, Depends(get_notification_service)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 20,
) -> NotificationListResponse:
    payload = service.history(page=page, page_size=page_size)
    return NotificationListResponse(
        items=[NotificationResponse.model_validate(item) for item in payload["items"]],
        total=payload["total"],
        page=payload["page"],
        page_size=payload["page_size"],
        total_pages=payload["total_pages"],
    )
