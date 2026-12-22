"""Notification lifecycle service for in-app database-backed notifications."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from math import ceil
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import Alert, Notification
from app.services.realtime_event_service import get_realtime_event_service

logger = logging.getLogger(__name__)


class NotificationServiceError(Exception):
    """Base notification service exception."""


class NotificationNotFoundError(NotificationServiceError):
    """Raised when notification id is invalid."""


class NotificationService:
    """Manage in-app notifications linked to alerts."""

    def __init__(self, db: Session):
        self.db = db
        self.realtime = get_realtime_event_service()

    def create_from_alert(self, alert: Alert) -> Notification:
        notification = Notification(
            alert_id=alert.id,
            charger_id=alert.charger_id,
            title=alert.title,
            message=alert.description,
            severity=alert.severity,
            is_read=False,
        )
        self.db.add(notification)
        self.db.flush()

        logger.info(
            "Notification created notification_id=%s alert_id=%s severity=%s",
            notification.id,
            alert.id,
            notification.severity.value,
        )
        self.realtime.broadcast_from_sync(
            {
                "event": "notification_created",
                "notification_id": notification.id,
                "alert_id": notification.alert_id,
                "charger_id": notification.charger_id,
                "severity": notification.severity.value,
                "created_at": notification.created_at,
            }
        )
        return notification

    def list_notifications(
        self,
        *,
        page: int,
        page_size: int,
        is_read: bool | None,
    ) -> dict[str, Any]:
        query = select(Notification)
        filters = []

        if is_read is not None:
            filters.append(Notification.is_read.is_(is_read))

        if filters:
            query = query.where(and_(*filters))

        total = int(self.db.scalar(select(func.count()).select_from(query.subquery())) or 0)
        items = list(
            self.db.scalars(
                query.order_by(Notification.created_at.desc(), Notification.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": ceil(total / page_size) if total else 0,
        }

    def get_unread_count(self) -> int:
        return int(self.db.scalar(select(func.count()).select_from(Notification).where(Notification.is_read.is_(False))) or 0)

    def mark_read(self, notification_id: int) -> Notification:
        notification = self.db.get(Notification, notification_id)
        if notification is None:
            raise NotificationNotFoundError(f"Notification with id '{notification_id}' not found")

        if not notification.is_read:
            notification.is_read = True
            notification.read_at = datetime.now(tz=timezone.utc)
            self._safe_commit("Failed to mark notification as read")
            logger.info("Notification marked read notification_id=%s", notification.id)
            self.realtime.broadcast_from_sync(
                {
                    "event": "notification_read",
                    "notification_id": notification.id,
                    "read_at": notification.read_at,
                }
            )

        return notification

    def mark_all_read(self) -> int:
        notifications = list(
            self.db.scalars(
                select(Notification).where(Notification.is_read.is_(False)).order_by(Notification.created_at.asc(), Notification.id.asc())
            ).all()
        )
        if not notifications:
            return 0

        timestamp = datetime.now(tz=timezone.utc)
        for item in notifications:
            item.is_read = True
            item.read_at = timestamp

        self._safe_commit("Failed to mark all notifications as read")
        logger.info("Notifications marked read count=%s", len(notifications))
        self.realtime.broadcast_from_sync(
            {
                "event": "notifications_read_all",
                "count": len(notifications),
                "read_at": timestamp,
            }
        )
        return len(notifications)

    def history(self, *, page: int, page_size: int) -> dict[str, Any]:
        return self.list_notifications(page=page, page_size=page_size, is_read=None)

    def _safe_commit(self, message: str) -> None:
        try:
            self.db.commit()
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise NotificationServiceError(message) from exc
