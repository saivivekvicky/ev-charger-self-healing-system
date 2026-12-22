"""Schemas for notification management APIs."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationResponse(BaseModel):
    id: int
    alert_id: int
    charger_id: int | None
    title: str
    message: str
    severity: str
    is_read: bool
    created_at: datetime
    read_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class NotificationReadResponse(BaseModel):
    notification: NotificationResponse


class NotificationReadAllResponse(BaseModel):
    updated: int


class NotificationUnreadCountResponse(BaseModel):
    unread_count: int
