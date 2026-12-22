"""Centralized alert management service and workflow integration hooks."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from math import ceil
from typing import Any

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import (
    Alert,
    AlertCategory,
    AlertSeverity,
    AlertStatus,
    Charger,
    ChargerStatus,
    Fault,
    FaultSeverity,
    RecoveryAction,
    RecoveryStatus,
)
from app.services.notification_service import NotificationService
from app.services.realtime_event_service import get_realtime_event_service

logger = logging.getLogger(__name__)


class AlertServiceError(Exception):
    """Base alert service exception."""


class AlertNotFoundError(AlertServiceError):
    """Raised when requested alert id does not exist."""


FAULT_CATEGORY_MAP: dict[str, AlertCategory] = {
    "OVERHEATING": AlertCategory.CHARGER_OVERHEATING,
    "LOW_VOLTAGE": AlertCategory.LOW_VOLTAGE,
    "OVERCURRENT": AlertCategory.OVERCURRENT,
    "COMMUNICATION_FAILURE": AlertCategory.COMMUNICATION_FAILURE,
    "POWER_FLUCTUATION": AlertCategory.POWER_FLUCTUATION,
}

FAULT_SEVERITY_MAP: dict[FaultSeverity, AlertSeverity] = {
    FaultSeverity.LOW: AlertSeverity.INFO,
    FaultSeverity.MEDIUM: AlertSeverity.WARNING,
    FaultSeverity.HIGH: AlertSeverity.CRITICAL,
    FaultSeverity.CRITICAL: AlertSeverity.CRITICAL,
}


class AlertService:
    """Create, deduplicate, acknowledge, resolve, and summarize alerts."""

    def __init__(self, db: Session):
        self.db = db
        self.notification_service = NotificationService(db)
        self.realtime = get_realtime_event_service()

    def create_alert(
        self,
        *,
        category: AlertCategory,
        severity: AlertSeverity,
        title: str,
        description: str,
        charger_id: int | None = None,
        fault_id: int | None = None,
        recovery_action_id: int | None = None,
        metadata: dict | None = None,
        dedup_key: str | None = None,
        auto_notify: bool = True,
    ) -> tuple[Alert, bool]:
        effective_dedup_key = dedup_key or self._build_dedup_key(
            category=category,
            charger_id=charger_id,
            fault_id=fault_id,
            recovery_action_id=recovery_action_id,
            title=title,
        )

        duplicate = self._find_open_duplicate(effective_dedup_key)
        if duplicate is not None:
            logger.info(
                "Duplicate alert prevented dedup_key=%s existing_alert_id=%s category=%s",
                effective_dedup_key,
                duplicate.id,
                category.value,
            )
            return duplicate, False

        alert = Alert(
            charger_id=charger_id,
            fault_id=fault_id,
            recovery_action_id=recovery_action_id,
            category=category,
            severity=severity,
            title=title,
            description=description,
            status=AlertStatus.ACTIVE,
            dedup_key=effective_dedup_key,
            alert_metadata=metadata,
        )
        self.db.add(alert)
        self.db.flush()

        logger.info(
            "Alert generated alert_id=%s category=%s severity=%s charger_id=%s fault_id=%s recovery_action_id=%s",
            alert.id,
            alert.category.value,
            alert.severity.value,
            alert.charger_id,
            alert.fault_id,
            alert.recovery_action_id,
        )

        if auto_notify:
            self.notification_service.create_from_alert(alert)

        self.realtime.broadcast_from_sync(
            {
                "event": "alert_created",
                "alert_id": alert.id,
                "category": alert.category.value,
                "severity": alert.severity.value,
                "status": alert.status.value,
                "charger_id": alert.charger_id,
                "fault_id": alert.fault_id,
                "recovery_action_id": alert.recovery_action_id,
                "created_at": alert.created_at,
            }
        )
        return alert, True

    def list_alerts(
        self,
        *,
        page: int,
        page_size: int,
        charger_id: int | None,
        severity: AlertSeverity | None,
        category: AlertCategory | None,
        status_filter: AlertStatus | None,
    ) -> dict[str, Any]:
        query = select(Alert)
        filters = []

        if charger_id is not None:
            filters.append(Alert.charger_id == charger_id)
        if severity is not None:
            filters.append(Alert.severity == severity)
        if category is not None:
            filters.append(Alert.category == category)
        if status_filter is not None:
            filters.append(Alert.status == status_filter)

        if filters:
            query = query.where(and_(*filters))

        total = int(self.db.scalar(select(func.count()).select_from(query.subquery())) or 0)
        items = list(
            self.db.scalars(
                query.order_by(Alert.created_at.desc(), Alert.id.desc()).offset((page - 1) * page_size).limit(page_size)
            ).all()
        )

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": ceil(total / page_size) if total else 0,
        }

    def get_alert(self, alert_id: int) -> Alert:
        alert = self.db.get(Alert, alert_id)
        if alert is None:
            raise AlertNotFoundError(f"Alert with id '{alert_id}' not found")
        return alert

    def get_summary(self) -> dict[str, Any]:
        summary = self.db.execute(
            select(
                func.count(Alert.id).label("total"),
                func.coalesce(func.sum(case((Alert.status == AlertStatus.ACTIVE, 1), else_=0)), 0).label("active"),
                func.coalesce(func.sum(case((Alert.status == AlertStatus.ACKNOWLEDGED, 1), else_=0)), 0).label(
                    "acknowledged"
                ),
                func.coalesce(func.sum(case((Alert.status == AlertStatus.RESOLVED, 1), else_=0)), 0).label("resolved"),
                func.coalesce(func.sum(case((Alert.severity == AlertSeverity.INFO, 1), else_=0)), 0).label("info"),
                func.coalesce(func.sum(case((Alert.severity == AlertSeverity.WARNING, 1), else_=0)), 0).label("warning"),
                func.coalesce(func.sum(case((Alert.severity == AlertSeverity.CRITICAL, 1), else_=0)), 0).label("critical"),
            )
        ).mappings().one()

        return {
            "total": int(summary["total"]),
            "active": int(summary["active"]),
            "acknowledged": int(summary["acknowledged"]),
            "resolved": int(summary["resolved"]),
            "severity": {
                "INFO": int(summary["info"]),
                "WARNING": int(summary["warning"]),
                "CRITICAL": int(summary["critical"]),
            },
        }

    def acknowledge(self, alert_id: int) -> Alert:
        alert = self.get_alert(alert_id)
        if alert.status == AlertStatus.RESOLVED:
            return alert

        if alert.status != AlertStatus.ACKNOWLEDGED:
            alert.status = AlertStatus.ACKNOWLEDGED
            alert.acknowledged_at = datetime.now(tz=timezone.utc)
            self._safe_commit("Failed to acknowledge alert")
            logger.info("Alert acknowledged alert_id=%s", alert.id)
            self.realtime.broadcast_from_sync(
                {
                    "event": "alert_acknowledged",
                    "alert_id": alert.id,
                    "status": alert.status.value,
                    "acknowledged_at": alert.acknowledged_at,
                }
            )
        return alert

    def resolve(self, alert_id: int, *, resolution_details: str | None = None) -> Alert:
        alert = self.get_alert(alert_id)
        if alert.status != AlertStatus.RESOLVED:
            self._resolve_alert_instance(alert, resolution_details=resolution_details)
            self._safe_commit("Failed to resolve alert")
            logger.info("Alert resolved alert_id=%s", alert.id)
        return alert

    def get_charger_history(self, charger_id: int, *, page: int, page_size: int) -> dict[str, Any]:
        charger = self.db.get(Charger, charger_id)
        if charger is None:
            raise AlertServiceError(f"Charger with id '{charger_id}' not found")

        return self.list_alerts(
            page=page,
            page_size=page_size,
            charger_id=charger_id,
            severity=None,
            category=None,
            status_filter=None,
        )

    def handle_charger_health_transition(
        self,
        *,
        charger_id: int,
        old_status: ChargerStatus,
        new_status: ChargerStatus,
        health_score: float,
    ) -> None:
        try:
            with self.db.begin_nested():
                if new_status == ChargerStatus.OFFLINE:
                    self.create_alert(
                        category=AlertCategory.CHARGER_OFFLINE,
                        severity=AlertSeverity.CRITICAL,
                        title="Charger offline",
                        description=f"Charger {charger_id} is offline and not reporting heartbeat.",
                        charger_id=charger_id,
                        metadata={"old_status": old_status.value, "new_status": new_status.value},
                    )
                elif new_status == ChargerStatus.FAULTY:
                    self.create_alert(
                        category=AlertCategory.CRITICAL_FAULT,
                        severity=AlertSeverity.CRITICAL,
                        title="Charger critical health",
                        description=f"Charger {charger_id} entered critical health state (score={health_score:.2f}).",
                        charger_id=charger_id,
                        metadata={"old_status": old_status.value, "new_status": new_status.value, "health_score": health_score},
                    )
                elif new_status == ChargerStatus.WARNING:
                    self.create_alert(
                        category=AlertCategory.SYSTEM_WARNING,
                        severity=AlertSeverity.WARNING,
                        title="Charger warning state",
                        description=f"Charger {charger_id} entered warning health state (score={health_score:.2f}).",
                        charger_id=charger_id,
                        metadata={"old_status": old_status.value, "new_status": new_status.value, "health_score": health_score},
                    )

                if new_status == ChargerStatus.ONLINE:
                    self.resolve_open_alerts(
                        charger_id=charger_id,
                        categories=[
                            AlertCategory.CHARGER_OFFLINE,
                            AlertCategory.SYSTEM_WARNING,
                            AlertCategory.CRITICAL_FAULT,
                        ],
                        reason="Charger health returned to ONLINE.",
                    )
        except Exception as exc:
            logger.warning("Alert health transition hook skipped charger_id=%s reason=%s", charger_id, str(exc))

    def handle_fault_detected(self, fault: Fault) -> None:
        category = FAULT_CATEGORY_MAP.get(fault.fault_type)
        if category is None:
            return

        severity = FAULT_SEVERITY_MAP.get(fault.severity, AlertSeverity.WARNING)

        try:
            with self.db.begin_nested():
                self.create_alert(
                    category=category,
                    severity=severity,
                    title=f"{fault.fault_type.replace('_', ' ').title()} detected",
                    description=f"Fault detected for charger {fault.charger_id}: {fault.description}",
                    charger_id=fault.charger_id,
                    fault_id=fault.id,
                    metadata={"fault_type": fault.fault_type, "fault_severity": fault.severity.value},
                )
        except Exception as exc:
            logger.warning("Alert fault hook skipped fault_id=%s reason=%s", fault.id, str(exc))

    def handle_fault_resolved(self, fault: Fault) -> None:
        category = FAULT_CATEGORY_MAP.get(fault.fault_type)
        if category is None:
            return

        try:
            with self.db.begin_nested():
                self.resolve_open_alerts(
                    charger_id=fault.charger_id,
                    fault_id=fault.id,
                    categories=[category],
                    reason="Underlying fault is resolved.",
                )
        except Exception as exc:
            logger.warning("Alert fault-resolve hook skipped fault_id=%s reason=%s", fault.id, str(exc))

    def handle_recovery_success(self, action: RecoveryAction) -> None:
        if action.status != RecoveryStatus.SUCCESS or action.verification_result is not True:
            return

        try:
            with self.db.begin_nested():
                self.create_alert(
                    category=AlertCategory.RECOVERY_SUCCESS,
                    severity=AlertSeverity.INFO,
                    title="Recovery succeeded",
                    description=(
                        f"Recovery action {action.id} succeeded for charger {action.charger_id} "
                        f"after telemetry verification."
                    ),
                    charger_id=action.charger_id,
                    fault_id=action.fault_id,
                    recovery_action_id=action.id,
                    metadata={
                        "attempt_number": action.attempt_number,
                        "max_retries": action.max_retries,
                        "verification_result": action.verification_result,
                    },
                    dedup_key=f"recovery-success:{action.id}",
                )

                self.resolve_open_alerts(
                    charger_id=action.charger_id,
                    fault_id=action.fault_id,
                    categories=[AlertCategory.RECOVERY_FAILED],
                    reason="Recovery eventually succeeded.",
                )
        except Exception as exc:
            logger.warning("Alert recovery-success hook skipped action_id=%s reason=%s", action.id, str(exc))

    def handle_recovery_failure(self, action: RecoveryAction, *, retries_exhausted: bool) -> None:
        if action.status != RecoveryStatus.FAILED:
            return

        severity = AlertSeverity.CRITICAL if retries_exhausted else AlertSeverity.WARNING
        detail = (
            "Automatic recovery retries exhausted."
            if retries_exhausted
            else "Recovery attempt failed and condition persists after verification."
        )

        try:
            with self.db.begin_nested():
                self.create_alert(
                    category=AlertCategory.RECOVERY_FAILED,
                    severity=severity,
                    title="Recovery failed",
                    description=f"Recovery action {action.id} failed for charger {action.charger_id}. {detail}",
                    charger_id=action.charger_id,
                    fault_id=action.fault_id,
                    recovery_action_id=action.id,
                    metadata={
                        "attempt_number": action.attempt_number,
                        "max_retries": action.max_retries,
                        "retries_exhausted": retries_exhausted,
                    },
                    dedup_key=f"recovery-failed:{action.id}",
                )
        except Exception as exc:
            logger.warning("Alert recovery-failure hook skipped action_id=%s reason=%s", action.id, str(exc))

    def resolve_open_alerts(
        self,
        *,
        categories: list[AlertCategory],
        charger_id: int | None = None,
        fault_id: int | None = None,
        reason: str | None = None,
    ) -> int:
        filters = [
            Alert.category.in_(categories),
            Alert.status.in_([AlertStatus.ACTIVE, AlertStatus.ACKNOWLEDGED]),
        ]
        if charger_id is not None:
            filters.append(Alert.charger_id == charger_id)
        if fault_id is not None:
            filters.append(or_(Alert.fault_id == fault_id, Alert.fault_id.is_(None)))

        candidates = list(self.db.scalars(select(Alert).where(and_(*filters))).all())
        if not candidates:
            return 0

        for alert in candidates:
            self._resolve_alert_instance(alert, resolution_details=reason)

        return len(candidates)

    def _resolve_alert_instance(self, alert: Alert, *, resolution_details: str | None) -> None:
        alert.status = AlertStatus.RESOLVED
        alert.resolved_at = datetime.now(tz=timezone.utc)
        if resolution_details:
            alert.resolution_details = resolution_details
        logger.info("Alert resolved alert_id=%s category=%s", alert.id, alert.category.value)
        self.realtime.broadcast_from_sync(
            {
                "event": "alert_resolved",
                "alert_id": alert.id,
                "status": alert.status.value,
                "resolved_at": alert.resolved_at,
            }
        )

    def _find_open_duplicate(self, dedup_key: str) -> Alert | None:
        return self.db.scalar(
            select(Alert)
            .where(
                Alert.dedup_key == dedup_key,
                Alert.status.in_([AlertStatus.ACTIVE, AlertStatus.ACKNOWLEDGED]),
            )
            .order_by(Alert.created_at.desc(), Alert.id.desc())
            .limit(1)
        )

    def _build_dedup_key(
        self,
        *,
        category: AlertCategory,
        charger_id: int | None,
        fault_id: int | None,
        recovery_action_id: int | None,
        title: str,
    ) -> str:
        return ":".join(
            [
                category.value,
                f"charger={charger_id or 'none'}",
                f"fault={fault_id or 'none'}",
                f"recovery={recovery_action_id or 'none'}",
                f"title={title.strip().lower()}",
            ]
        )

    def _safe_commit(self, message: str) -> None:
        try:
            self.db.commit()
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise AlertServiceError(message) from exc
