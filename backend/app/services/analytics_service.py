"""Monitoring, analytics, and dashboard aggregation services."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from math import ceil
from typing import Any

from sqlalchemy import and_, case, cast, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    Charger,
    ChargerStatus,
    ChargerStatusHistory,
    Fault,
    FaultSeverity,
    FaultStatus,
    RecoveryAction,
    RecoveryStatus,
    Telemetry,
)

settings = get_settings()

ACTIVE_FAULT_STATUSES = [FaultStatus.OPEN, FaultStatus.INVESTIGATING, FaultStatus.ESCALATED]
ACTIVE_RECOVERY_STATUSES = [RecoveryStatus.PENDING, RecoveryStatus.IN_PROGRESS]
DOWNTIME_STATUSES = {ChargerStatus.OFFLINE, ChargerStatus.FAULTY}


class AnalyticsServiceError(Exception):
    """Base analytics service exception."""


class AnalyticsNotFoundError(AnalyticsServiceError):
    """Raised when required analytics resource is missing."""


class AnalyticsValidationError(AnalyticsServiceError):
    """Raised for invalid analytics query arguments."""


class AnalyticsService:
    """Service for charger health, availability, fault, recovery, telemetry, and dashboard analytics."""

    def __init__(self, db: Session):
        self.db = db

    def get_dashboard_summary(self) -> dict[str, Any]:
        charger_stats = self.db.execute(
            select(
                func.count(Charger.id).label("total"),
                func.coalesce(func.sum(case((Charger.status == ChargerStatus.ONLINE, 1), else_=0)), 0).label("online"),
                func.coalesce(func.sum(case((Charger.status == ChargerStatus.OFFLINE, 1), else_=0)), 0).label("offline"),
                func.coalesce(func.sum(case((Charger.status == ChargerStatus.WARNING, 1), else_=0)), 0).label("warning"),
                func.coalesce(func.sum(case((Charger.status == ChargerStatus.FAULTY, 1), else_=0)), 0).label("critical"),
                func.coalesce(func.sum(case((Charger.status == ChargerStatus.RECOVERING, 1), else_=0)), 0).label("recovering"),
            )
        ).mappings().one()

        total_faults = int(self.db.scalar(select(func.count()).select_from(Fault)) or 0)
        active_faults = int(
            self.db.scalar(select(func.count()).select_from(Fault).where(Fault.status.in_(ACTIVE_FAULT_STATUSES))) or 0
        )

        recovery_summary = self.get_recovery_summary(
            charger_id=None,
            fault_type=None,
            severity=None,
            start_time=None,
            end_time=None,
        )

        total_energy = float(self.db.scalar(select(func.coalesce(func.sum(Telemetry.energy_delivered), 0.0))) or 0.0)

        health_list = self.get_charger_health_list(page=1, page_size=10000)
        average_health = (
            round(sum(item["overall_health_score"] for item in health_list["items"]) / len(health_list["items"]), 2)
            if health_list["items"]
            else 0.0
        )

        availability = self.get_availability_summary(start_time=None, end_time=None)
        system_uptime = availability["uptime_percentage"] if availability["reliable_charger_count"] > 0 else None

        return {
            "total_chargers": int(charger_stats["total"]),
            "online_chargers": int(charger_stats["online"]),
            "offline_chargers": int(charger_stats["offline"]),
            "chargers_in_warning_state": int(charger_stats["warning"]),
            "chargers_in_critical_state": int(charger_stats["critical"]),
            "chargers_recovering": int(charger_stats["recovering"]),
            "total_active_faults": active_faults,
            "total_faults": total_faults,
            "total_recovery_attempts": recovery_summary["total_recovery_attempts"],
            "successful_recoveries": recovery_summary["successful_recoveries"],
            "failed_recoveries": recovery_summary["failed_recoveries"],
            "overall_recovery_success_rate": recovery_summary["recovery_success_percentage"],
            "average_charger_health_score": average_health,
            "total_energy_delivered": round(total_energy, 3),
            "system_uptime_percentage": system_uptime,
            "uptime_reliable": availability["reliable_charger_count"] > 0,
        }

    def get_charger_health_list(self, *, page: int, page_size: int) -> dict[str, Any]:
        total = int(self.db.scalar(select(func.count()).select_from(Charger)) or 0)
        if total == 0:
            return {"items": [], "total": 0, "page": page, "page_size": page_size, "total_pages": 0}

        latest_telemetry_subq = (
            select(Telemetry.charger_id.label("charger_id"), func.max(Telemetry.id).label("latest_id"))
            .group_by(Telemetry.charger_id)
            .subquery()
        )

        active_faults_subq = (
            select(Fault.charger_id.label("charger_id"), func.count(Fault.id).label("active_fault_count"))
            .where(Fault.status.in_(ACTIVE_FAULT_STATUSES))
            .group_by(Fault.charger_id)
            .subquery()
        )

        recovery_subq = (
            select(
                RecoveryAction.charger_id.label("charger_id"),
                func.max(func.coalesce(RecoveryAction.completed_at, RecoveryAction.started_at)).label("last_recovery_at"),
                func.sum(case((RecoveryAction.status.in_(ACTIVE_RECOVERY_STATUSES), 1), else_=0)).label(
                    "active_recovery_count"
                ),
            )
            .group_by(RecoveryAction.charger_id)
            .subquery()
        )

        query = (
            select(
                Charger,
                Telemetry,
                func.coalesce(active_faults_subq.c.active_fault_count, 0).label("active_fault_count"),
                recovery_subq.c.last_recovery_at,
                func.coalesce(recovery_subq.c.active_recovery_count, 0).label("active_recovery_count"),
            )
            .outerjoin(latest_telemetry_subq, latest_telemetry_subq.c.charger_id == Charger.id)
            .outerjoin(Telemetry, Telemetry.id == latest_telemetry_subq.c.latest_id)
            .outerjoin(active_faults_subq, active_faults_subq.c.charger_id == Charger.id)
            .outerjoin(recovery_subq, recovery_subq.c.charger_id == Charger.id)
            .order_by(Charger.id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )

        rows = self.db.execute(query).all()
        items = [
            self._build_health_payload(
                charger=row[0],
                telemetry=row[1],
                active_fault_count=int(row[2] or 0),
                last_recovery_at=row[3],
                active_recovery_count=int(row[4] or 0),
            )
            for row in rows
        ]

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": ceil(total / page_size) if total else 0,
        }

    def get_charger_health(self, charger_id: int) -> dict[str, Any]:
        payload = self.get_charger_health_list(page=1, page_size=10000)
        for item in payload["items"]:
            if item["charger_id"] == charger_id:
                return item
        raise AnalyticsNotFoundError(f"Charger with id '{charger_id}' not found")

    def get_charger_availability(
        self,
        charger_id: int,
        *,
        start_time: datetime | None,
        end_time: datetime | None,
    ) -> dict[str, Any]:
        charger = self.db.get(Charger, charger_id)
        if charger is None:
            raise AnalyticsNotFoundError(f"Charger with id '{charger_id}' not found")

        range_start, range_end = self._normalize_period(start_time=start_time, end_time=end_time)

        first_history_ts = self.db.scalar(
            select(func.min(ChargerStatusHistory.changed_at)).where(ChargerStatusHistory.charger_id == charger_id)
        )

        if first_history_ts is None:
            return self._availability_empty(charger_id=charger_id, period_start=range_start, period_end=range_end)

        previous_event = self.db.scalar(
            select(ChargerStatusHistory)
            .where(
                ChargerStatusHistory.charger_id == charger_id,
                ChargerStatusHistory.changed_at < range_start,
            )
            .order_by(ChargerStatusHistory.changed_at.desc())
            .limit(1)
        )

        in_range_events = list(
            self.db.scalars(
                select(ChargerStatusHistory)
                .where(
                    ChargerStatusHistory.charger_id == charger_id,
                    ChargerStatusHistory.changed_at >= range_start,
                    ChargerStatusHistory.changed_at <= range_end,
                )
                .order_by(ChargerStatusHistory.changed_at.asc(), ChargerStatusHistory.id.asc())
            ).all()
        )

        if previous_event is None and not in_range_events:
            return self._availability_empty(charger_id=charger_id, period_start=range_start, period_end=range_end)

        if previous_event is not None:
            current_status = previous_event.status
            cursor = range_start
            reliable_start = range_start
            events_iter = in_range_events
        else:
            first_event = in_range_events[0]
            current_status = first_event.status
            cursor = max(self._to_utc(first_event.changed_at), range_start)
            reliable_start = cursor
            events_iter = in_range_events[1:]

        uptime_seconds = 0.0
        downtime_seconds = 0.0
        offline_events = 0
        downtime_segments: list[float] = []

        for event in events_iter:
            event_time = min(self._to_utc(event.changed_at), range_end)
            if event_time > cursor:
                segment_seconds = (event_time - cursor).total_seconds()
                if current_status in DOWNTIME_STATUSES:
                    downtime_seconds += segment_seconds
                    downtime_segments.append(segment_seconds)
                else:
                    uptime_seconds += segment_seconds

            if current_status not in DOWNTIME_STATUSES and event.status in DOWNTIME_STATUSES:
                offline_events += 1

            current_status = event.status
            cursor = event_time

        if range_end > cursor:
            tail_seconds = (range_end - cursor).total_seconds()
            if current_status in DOWNTIME_STATUSES:
                downtime_seconds += tail_seconds
                downtime_segments.append(tail_seconds)
            else:
                uptime_seconds += tail_seconds

        total_seconds = max((range_end - reliable_start).total_seconds(), 0.0)
        if total_seconds <= 0:
            return self._availability_empty(charger_id=charger_id, period_start=range_start, period_end=range_end)

        avg_downtime = (sum(downtime_segments) / len(downtime_segments)) if downtime_segments else 0.0
        longest_downtime = max(downtime_segments) if downtime_segments else 0.0

        return {
            "charger_id": charger_id,
            "period_start": range_start,
            "period_end": range_end,
            "reliable": True,
            "reliable_data_start": reliable_start,
            "total_monitoring_duration_seconds": round(total_seconds, 2),
            "uptime_duration_seconds": round(uptime_seconds, 2),
            "downtime_duration_seconds": round(downtime_seconds, 2),
            "uptime_percentage": round((uptime_seconds / total_seconds) * 100, 2),
            "downtime_percentage": round((downtime_seconds / total_seconds) * 100, 2),
            "offline_events": offline_events,
            "average_downtime_duration_seconds": round(avg_downtime, 2),
            "longest_downtime_duration_seconds": round(longest_downtime, 2),
        }

    def get_availability_summary(self, *, start_time: datetime | None, end_time: datetime | None) -> dict[str, Any]:
        range_start, range_end = self._normalize_period(start_time=start_time, end_time=end_time)
        charger_ids = list(self.db.scalars(select(Charger.id).order_by(Charger.id.asc())).all())

        if not charger_ids:
            return {
                "period_start": range_start,
                "period_end": range_end,
                "charger_count": 0,
                "reliable_charger_count": 0,
                "total_monitoring_duration_seconds": 0.0,
                "total_uptime_duration_seconds": 0.0,
                "total_downtime_duration_seconds": 0.0,
                "uptime_percentage": 0.0,
                "downtime_percentage": 0.0,
                "offline_events": 0,
                "average_downtime_duration_seconds": 0.0,
                "longest_downtime_duration_seconds": 0.0,
            }

        charger_metrics = [
            self.get_charger_availability(charger_id, start_time=range_start, end_time=range_end) for charger_id in charger_ids
        ]
        reliable = [item for item in charger_metrics if item["reliable"]]

        total_monitoring = sum(item["total_monitoring_duration_seconds"] for item in reliable)
        total_uptime = sum(item["uptime_duration_seconds"] for item in reliable)
        total_downtime = sum(item["downtime_duration_seconds"] for item in reliable)
        offline_events = sum(item["offline_events"] for item in reliable)

        downtime_values = [item["average_downtime_duration_seconds"] for item in reliable if item["average_downtime_duration_seconds"] > 0]
        longest_values = [item["longest_downtime_duration_seconds"] for item in reliable if item["longest_downtime_duration_seconds"] > 0]

        uptime_percentage = round((total_uptime / total_monitoring) * 100, 2) if total_monitoring else 0.0
        downtime_percentage = round((total_downtime / total_monitoring) * 100, 2) if total_monitoring else 0.0

        return {
            "period_start": range_start,
            "period_end": range_end,
            "charger_count": len(charger_metrics),
            "reliable_charger_count": len(reliable),
            "total_monitoring_duration_seconds": round(total_monitoring, 2),
            "total_uptime_duration_seconds": round(total_uptime, 2),
            "total_downtime_duration_seconds": round(total_downtime, 2),
            "uptime_percentage": uptime_percentage,
            "downtime_percentage": downtime_percentage,
            "offline_events": offline_events,
            "average_downtime_duration_seconds": round(sum(downtime_values) / len(downtime_values), 2)
            if downtime_values
            else 0.0,
            "longest_downtime_duration_seconds": round(max(longest_values), 2) if longest_values else 0.0,
        }

    def get_fault_summary(
        self,
        *,
        charger_id: int | None,
        fault_type: str | None,
        severity: str | None,
        start_time: datetime | None,
        end_time: datetime | None,
    ) -> dict[str, Any]:
        filters = self._fault_filters(
            charger_id=charger_id,
            fault_type=fault_type,
            severity=severity,
            start_time=start_time,
            end_time=end_time,
        )

        total = int(self.db.scalar(select(func.count(func.distinct(Fault.id))).where(*filters)) or 0)
        active = int(
            self.db.scalar(
                select(func.count(func.distinct(Fault.id))).where(*filters, Fault.status.in_(ACTIVE_FAULT_STATUSES))
            )
            or 0
        )
        resolved = int(
            self.db.scalar(select(func.count(func.distinct(Fault.id))).where(*filters, Fault.status == FaultStatus.RESOLVED)) or 0
        )

        by_type = self.db.execute(
            select(Fault.fault_type, func.count(func.distinct(Fault.id)).label("count"))
            .where(*filters)
            .group_by(Fault.fault_type)
            .order_by(func.count(func.distinct(Fault.id)).desc(), Fault.fault_type.asc())
        ).all()

        by_severity = self.db.execute(
            select(Fault.severity, func.count(func.distinct(Fault.id)).label("count"))
            .where(*filters)
            .group_by(Fault.severity)
            .order_by(func.count(func.distinct(Fault.id)).desc())
        ).all()

        most_frequent = by_type[0][0] if by_type else None

        avg_resolution_seconds = float(
            self.db.scalar(
                select(func.coalesce(func.avg(self._duration_seconds_expr(Fault.resolved_at, Fault.detected_at)), 0.0)).where(
                    *filters,
                    Fault.status == FaultStatus.RESOLVED,
                    Fault.resolved_at.is_not(None),
                )
            )
            or 0.0
        )

        recurrence_subq = (
            select(Fault.charger_id, Fault.fault_type, func.count(Fault.id).label("records"))
            .where(*filters)
            .group_by(Fault.charger_id, Fault.fault_type)
            .having(func.count(Fault.id) > 1)
            .subquery()
        )
        recurrence_count = int(
            self.db.scalar(
                select(func.coalesce(func.sum(recurrence_subq.c.records - 1), 0)).select_from(recurrence_subq)
            )
            or 0
        )

        return {
            "total_faults": total,
            "active_faults": active,
            "resolved_faults": resolved,
            "most_frequent_fault_type": most_frequent,
            "average_fault_resolution_time_seconds": round(avg_resolution_seconds, 2),
            "fault_recurrence_count": recurrence_count,
            "by_fault_type": [{"key": key, "count": int(count)} for key, count in by_type],
            "by_severity": [
                {"key": key.value if hasattr(key, "value") else str(key), "count": int(count)} for key, count in by_severity
            ],
        }

    def get_fault_trends(
        self,
        *,
        charger_id: int | None,
        fault_type: str | None,
        severity: str | None,
        start_time: datetime | None,
        end_time: datetime | None,
        interval: str,
    ) -> dict[str, Any]:
        filters = self._fault_filters(
            charger_id=charger_id,
            fault_type=fault_type,
            severity=severity,
            start_time=start_time,
            end_time=end_time,
        )
        bucket_expr = self._bucket_expr(Fault.detected_at, interval)

        rows = self.db.execute(
            select(bucket_expr.label("bucket"), func.count(func.distinct(Fault.id)).label("count"))
            .where(*filters)
            .group_by(bucket_expr)
            .order_by(bucket_expr)
        ).all()

        return {
            "interval": interval,
            "points": [{"bucket": self._bucket_to_datetime(bucket), "count": int(count)} for bucket, count in rows],
        }

    def get_faults_by_charger(
        self,
        *,
        charger_id: int | None,
        fault_type: str | None,
        severity: str | None,
        start_time: datetime | None,
        end_time: datetime | None,
        page: int,
        page_size: int,
    ) -> dict[str, Any]:
        filters = self._fault_filters(
            charger_id=charger_id,
            fault_type=fault_type,
            severity=severity,
            start_time=start_time,
            end_time=end_time,
        )

        grouped_subq = (
            select(Fault.charger_id.label("charger_id"), func.count(func.distinct(Fault.id)).label("fault_count"))
            .where(*filters)
            .group_by(Fault.charger_id)
            .subquery()
        )

        total = int(self.db.scalar(select(func.count()).select_from(grouped_subq)) or 0)

        rows = self.db.execute(
            select(grouped_subq.c.charger_id, grouped_subq.c.fault_count, Charger.charger_code)
            .join(Charger, Charger.id == grouped_subq.c.charger_id)
            .order_by(grouped_subq.c.fault_count.desc(), grouped_subq.c.charger_id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()

        return {
            "items": [
                {"charger_id": int(charger_id_value), "charger_code": code, "fault_count": int(count)}
                for charger_id_value, count, code in rows
            ],
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": ceil(total / page_size) if total else 0,
        }

    def get_recovery_summary(
        self,
        *,
        charger_id: int | None,
        fault_type: str | None,
        severity: str | None,
        start_time: datetime | None,
        end_time: datetime | None,
    ) -> dict[str, Any]:
        filtered_subq = self._filtered_recovery_subquery(
            charger_id=charger_id,
            fault_type=fault_type,
            severity=severity,
            start_time=start_time,
            end_time=end_time,
        )

        total_attempts = int(self.db.scalar(select(func.count()).select_from(filtered_subq)) or 0)
        total_retries = int(self.db.scalar(select(func.coalesce(func.sum(filtered_subq.c.retry_count), 0))) or 0)

        final_subq = self._final_recovery_subquery(filtered_subq)

        successful = int(
            self.db.scalar(select(func.count()).select_from(final_subq).where(final_subq.c.status == RecoveryStatus.SUCCESS)) or 0
        )
        failed = int(
            self.db.scalar(select(func.count()).select_from(final_subq).where(final_subq.c.status == RecoveryStatus.FAILED)) or 0
        )
        pending = int(
            self.db.scalar(
                select(func.count())
                .select_from(final_subq)
                .where(final_subq.c.status.in_([RecoveryStatus.PENDING, RecoveryStatus.IN_PROGRESS]))
            )
            or 0
        )

        final_total = successful + failed + pending
        success_pct = round((successful / final_total) * 100, 2) if final_total else 0.0
        failure_pct = round((failed / final_total) * 100, 2) if final_total else 0.0

        avg_duration = float(
            self.db.scalar(
                select(func.coalesce(func.avg(self._duration_seconds_expr(filtered_subq.c.completed_at, filtered_subq.c.started_at)), 0.0)).where(
                    filtered_subq.c.completed_at.is_not(None)
                )
            )
            or 0.0
        )

        by_type_rows = self.db.execute(
            select(
                final_subq.c.fault_type,
                func.count().label("total"),
                func.sum(case((final_subq.c.status == RecoveryStatus.SUCCESS, 1), else_=0)).label("success"),
                func.sum(case((final_subq.c.status == RecoveryStatus.FAILED, 1), else_=0)).label("failed"),
            )
            .group_by(final_subq.c.fault_type)
            .order_by(func.count().desc(), final_subq.c.fault_type.asc())
        ).all()

        by_charger_rows = self.db.execute(
            select(
                final_subq.c.charger_id,
                final_subq.c.charger_code,
                func.count().label("total"),
                func.sum(case((final_subq.c.status == RecoveryStatus.SUCCESS, 1), else_=0)).label("success"),
                func.sum(case((final_subq.c.status == RecoveryStatus.FAILED, 1), else_=0)).label("failed"),
                func.sum(case((final_subq.c.status.in_([RecoveryStatus.PENDING, RecoveryStatus.IN_PROGRESS]), 1), else_=0)).label(
                    "pending"
                ),
            )
            .group_by(final_subq.c.charger_id, final_subq.c.charger_code)
            .order_by(func.count().desc(), final_subq.c.charger_id.asc())
        ).all()

        by_type = []
        for fault_type_key, total, success, failed_count in by_type_rows:
            total_value = int(total)
            success_value = int(success or 0)
            failed_value = int(failed_count or 0)
            by_type.append(
                {
                    "fault_type": fault_type_key,
                    "total": total_value,
                    "success": success_value,
                    "failed": failed_value,
                    "success_rate": round((success_value / total_value) * 100, 2) if total_value else 0.0,
                }
            )

        by_charger = []
        for charger_id_value, charger_code, total, success, failed_count, pending_count in by_charger_rows:
            total_value = int(total)
            success_value = int(success or 0)
            failed_value = int(failed_count or 0)
            pending_value = int(pending_count or 0)
            by_charger.append(
                {
                    "charger_id": int(charger_id_value),
                    "charger_code": charger_code,
                    "total": total_value,
                    "success": success_value,
                    "failed": failed_value,
                    "pending": pending_value,
                    "success_rate": round((success_value / total_value) * 100, 2) if total_value else 0.0,
                }
            )

        return {
            "total_recovery_attempts": total_attempts,
            "successful_recoveries": successful,
            "failed_recoveries": failed,
            "pending_recoveries": pending,
            "recovery_success_percentage": success_pct,
            "recovery_failure_percentage": failure_pct,
            "average_recovery_duration_seconds": round(avg_duration, 2),
            "total_retries": total_retries,
            "by_fault_type": by_type,
            "by_charger": by_charger,
        }

    def get_recovery_trends(
        self,
        *,
        charger_id: int | None,
        fault_type: str | None,
        severity: str | None,
        start_time: datetime | None,
        end_time: datetime | None,
        interval: str,
    ) -> dict[str, Any]:
        filtered_subq = self._filtered_recovery_subquery(
            charger_id=charger_id,
            fault_type=fault_type,
            severity=severity,
            start_time=start_time,
            end_time=end_time,
        )
        final_subq = self._final_recovery_subquery(filtered_subq)
        bucket_expr = self._bucket_expr(final_subq.c.started_at, interval)

        rows = self.db.execute(
            select(
                bucket_expr.label("bucket"),
                func.count().label("total"),
                func.sum(case((final_subq.c.status == RecoveryStatus.SUCCESS, 1), else_=0)).label("success"),
                func.sum(case((final_subq.c.status == RecoveryStatus.FAILED, 1), else_=0)).label("failed"),
                func.sum(case((final_subq.c.status.in_([RecoveryStatus.PENDING, RecoveryStatus.IN_PROGRESS]), 1), else_=0)).label(
                    "pending"
                ),
            )
            .group_by(bucket_expr)
            .order_by(bucket_expr)
        ).all()

        return {
            "interval": interval,
            "points": [
                {
                    "bucket": self._bucket_to_datetime(bucket),
                    "total": int(total),
                    "success": int(success or 0),
                    "failed": int(failed or 0),
                    "pending": int(pending or 0),
                }
                for bucket, total, success, failed, pending in rows
            ],
        }

    def get_recovery_by_charger(
        self,
        *,
        charger_id: int | None,
        fault_type: str | None,
        severity: str | None,
        start_time: datetime | None,
        end_time: datetime | None,
        page: int,
        page_size: int,
    ) -> dict[str, Any]:
        filtered_subq = self._filtered_recovery_subquery(
            charger_id=charger_id,
            fault_type=fault_type,
            severity=severity,
            start_time=start_time,
            end_time=end_time,
        )
        final_subq = self._final_recovery_subquery(filtered_subq)

        grouped_subq = (
            select(
                final_subq.c.charger_id.label("charger_id"),
                final_subq.c.charger_code.label("charger_code"),
                func.count().label("total"),
                func.sum(case((final_subq.c.status == RecoveryStatus.SUCCESS, 1), else_=0)).label("success"),
                func.sum(case((final_subq.c.status == RecoveryStatus.FAILED, 1), else_=0)).label("failed"),
                func.sum(case((final_subq.c.status.in_([RecoveryStatus.PENDING, RecoveryStatus.IN_PROGRESS]), 1), else_=0)).label(
                    "pending"
                ),
            )
            .group_by(final_subq.c.charger_id, final_subq.c.charger_code)
            .subquery()
        )

        total = int(self.db.scalar(select(func.count()).select_from(grouped_subq)) or 0)

        rows = self.db.execute(
            select(
                grouped_subq.c.charger_id,
                grouped_subq.c.charger_code,
                grouped_subq.c.total,
                grouped_subq.c.success,
                grouped_subq.c.failed,
                grouped_subq.c.pending,
            )
            .order_by(grouped_subq.c.total.desc(), grouped_subq.c.charger_id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()

        items = []
        for charger_id_value, charger_code, total_count, success, failed_count, pending_count in rows:
            total_value = int(total_count)
            success_value = int(success or 0)
            items.append(
                {
                    "charger_id": int(charger_id_value),
                    "charger_code": charger_code,
                    "total": total_value,
                    "success": success_value,
                    "failed": int(failed_count or 0),
                    "pending": int(pending_count or 0),
                    "success_rate": round((success_value / total_value) * 100, 2) if total_value else 0.0,
                }
            )

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": ceil(total / page_size) if total else 0,
        }

    def get_telemetry_summary(
        self,
        *,
        charger_id: int,
        start_time: datetime | None,
        end_time: datetime | None,
    ) -> dict[str, Any]:
        if self.db.get(Charger, charger_id) is None:
            raise AnalyticsNotFoundError(f"Charger with id '{charger_id}' not found")

        filters = [Telemetry.charger_id == charger_id]
        if start_time:
            filters.append(Telemetry.timestamp >= self._to_utc(start_time))
        if end_time:
            filters.append(Telemetry.timestamp <= self._to_utc(end_time))

        stats = self.db.execute(
            select(
                func.coalesce(func.avg(Telemetry.voltage), 0.0),
                func.coalesce(func.min(Telemetry.voltage), 0.0),
                func.coalesce(func.max(Telemetry.voltage), 0.0),
                func.coalesce(func.avg(Telemetry.current), 0.0),
                func.coalesce(func.max(Telemetry.current), 0.0),
                func.coalesce(func.avg(Telemetry.power_kw), 0.0),
                func.coalesce(func.max(Telemetry.power_kw), 0.0),
                func.coalesce(func.avg(Telemetry.temperature), 0.0),
                func.coalesce(func.max(Telemetry.temperature), 0.0),
                func.coalesce(func.sum(Telemetry.energy_delivered), 0.0),
                func.count(Telemetry.id),
                func.min(Telemetry.timestamp),
                func.max(Telemetry.timestamp),
            ).where(*filters)
        ).one()

        return {
            "charger_id": charger_id,
            "period_start": stats[11],
            "period_end": stats[12],
            "average_voltage": round(float(stats[0]), 3),
            "minimum_voltage": round(float(stats[1]), 3),
            "maximum_voltage": round(float(stats[2]), 3),
            "average_current": round(float(stats[3]), 3),
            "maximum_current": round(float(stats[4]), 3),
            "average_power": round(float(stats[5]), 3),
            "maximum_power": round(float(stats[6]), 3),
            "average_temperature": round(float(stats[7]), 3),
            "maximum_temperature": round(float(stats[8]), 3),
            "total_energy_delivered": round(float(stats[9]), 3),
            "telemetry_record_count": int(stats[10]),
        }

    def get_telemetry_trends(
        self,
        *,
        charger_id: int,
        start_time: datetime | None,
        end_time: datetime | None,
        interval: str,
    ) -> dict[str, Any]:
        if self.db.get(Charger, charger_id) is None:
            raise AnalyticsNotFoundError(f"Charger with id '{charger_id}' not found")

        filters = [Telemetry.charger_id == charger_id]
        if start_time:
            filters.append(Telemetry.timestamp >= self._to_utc(start_time))
        if end_time:
            filters.append(Telemetry.timestamp <= self._to_utc(end_time))

        bucket_expr = self._bucket_expr(Telemetry.timestamp, interval)
        rows = self.db.execute(
            select(
                bucket_expr.label("bucket"),
                func.coalesce(func.avg(Telemetry.voltage), 0.0),
                func.coalesce(func.avg(Telemetry.current), 0.0),
                func.coalesce(func.avg(Telemetry.temperature), 0.0),
                func.coalesce(func.avg(Telemetry.power_kw), 0.0),
                func.count(Telemetry.id),
            )
            .where(*filters)
            .group_by(bucket_expr)
            .order_by(bucket_expr)
        ).all()

        return {
            "charger_id": charger_id,
            "interval": interval,
            "points": [
                {
                    "bucket": self._bucket_to_datetime(bucket),
                    "average_voltage": round(float(avg_voltage), 3),
                    "average_current": round(float(avg_current), 3),
                    "average_temperature": round(float(avg_temp), 3),
                    "average_power": round(float(avg_power), 3),
                    "record_count": int(count),
                }
                for bucket, avg_voltage, avg_current, avg_temp, avg_power, count in rows
            ],
        }

    def _filtered_recovery_subquery(
        self,
        *,
        charger_id: int | None,
        fault_type: str | None,
        severity: str | None,
        start_time: datetime | None,
        end_time: datetime | None,
    ):
        query = (
            select(
                RecoveryAction.id.label("id"),
                RecoveryAction.fault_id.label("fault_id"),
                RecoveryAction.charger_id.label("charger_id"),
                RecoveryAction.status.label("status"),
                RecoveryAction.attempt_number.label("attempt_number"),
                RecoveryAction.retry_count.label("retry_count"),
                RecoveryAction.started_at.label("started_at"),
                RecoveryAction.completed_at.label("completed_at"),
                Fault.fault_type.label("fault_type"),
                Fault.severity.label("severity"),
                Charger.charger_code.label("charger_code"),
            )
            .join(Fault, Fault.id == RecoveryAction.fault_id)
            .join(Charger, Charger.id == RecoveryAction.charger_id)
        )

        filters = []
        if charger_id is not None:
            filters.append(RecoveryAction.charger_id == charger_id)
        if fault_type is not None:
            filters.append(Fault.fault_type == fault_type)
        if severity is not None:
            filters.append(Fault.severity == self._parse_severity(severity))
        if start_time is not None:
            filters.append(RecoveryAction.started_at >= self._to_utc(start_time))
        if end_time is not None:
            filters.append(RecoveryAction.started_at <= self._to_utc(end_time))

        if filters:
            query = query.where(and_(*filters))

        return query.subquery()

    def _final_recovery_subquery(self, filtered_subq):
        latest_attempt_subq = (
            select(
                filtered_subq.c.fault_id.label("fault_id"),
                func.max(filtered_subq.c.attempt_number).label("max_attempt"),
            )
            .group_by(filtered_subq.c.fault_id)
            .subquery()
        )

        final = (
            select(filtered_subq)
            .join(
                latest_attempt_subq,
                and_(
                    filtered_subq.c.fault_id == latest_attempt_subq.c.fault_id,
                    filtered_subq.c.attempt_number == latest_attempt_subq.c.max_attempt,
                ),
            )
            .subquery()
        )
        return final

    def _build_health_payload(
        self,
        *,
        charger: Charger,
        telemetry: Telemetry | None,
        active_fault_count: int,
        last_recovery_at: datetime | None,
        active_recovery_count: int,
    ) -> dict[str, Any]:
        now = datetime.now(tz=timezone.utc)
        telemetry_ts = self._to_utc(telemetry.timestamp) if telemetry else None
        telemetry_age = (now - telemetry_ts).total_seconds() if telemetry_ts else None
        telemetry_stale = telemetry_age is None or telemetry_age > settings.ANALYTICS_TELEMETRY_STALE_SECONDS

        score = float(charger.health_score)
        if telemetry_stale:
            score = min(score, 30.0)
        if active_fault_count > 0:
            score -= min(40.0, active_fault_count * 10.0)
        if charger.status == ChargerStatus.OFFLINE:
            score = min(score, 20.0)
        if telemetry is None:
            score = min(score, 10.0)
        score = round(max(0.0, min(100.0, score)), 2)

        if charger.status == ChargerStatus.RECOVERING or active_recovery_count > 0:
            health_status = "RECOVERING"
        elif telemetry_stale or charger.status == ChargerStatus.OFFLINE:
            health_status = "OFFLINE"
        elif charger.status == ChargerStatus.FAULTY or active_fault_count > 0 or score < 40:
            health_status = "CRITICAL"
        elif charger.status == ChargerStatus.WARNING or score < 70:
            health_status = "WARNING"
        else:
            health_status = "HEALTHY"

        return {
            "charger_id": charger.id,
            "charger_code": charger.charger_code,
            "current_status": charger.status.value,
            "health_status": health_status,
            "latest_voltage": telemetry.voltage if telemetry else None,
            "latest_current": telemetry.current if telemetry else None,
            "latest_power": telemetry.power_kw if telemetry else None,
            "latest_temperature": telemetry.temperature if telemetry else None,
            "latest_frequency": telemetry.frequency if telemetry else None,
            "latest_energy_delivered": telemetry.energy_delivered if telemetry else None,
            "active_fault_count": active_fault_count,
            "last_telemetry_received_at": telemetry_ts,
            "last_recovery_at": self._to_utc(last_recovery_at) if last_recovery_at else None,
            "overall_health_score": score,
        }

    def _fault_filters(
        self,
        *,
        charger_id: int | None,
        fault_type: str | None,
        severity: str | None,
        start_time: datetime | None,
        end_time: datetime | None,
    ) -> list[Any]:
        self._validate_range(start_time=start_time, end_time=end_time)
        filters: list[Any] = []
        if charger_id is not None:
            filters.append(Fault.charger_id == charger_id)
        if fault_type is not None:
            filters.append(Fault.fault_type == fault_type)
        if severity is not None:
            filters.append(Fault.severity == self._parse_severity(severity))
        if start_time is not None:
            filters.append(Fault.detected_at >= self._to_utc(start_time))
        if end_time is not None:
            filters.append(Fault.detected_at <= self._to_utc(end_time))
        return filters

    def _parse_severity(self, severity: str) -> FaultSeverity:
        try:
            return FaultSeverity(severity)
        except ValueError as exc:
            allowed = ", ".join(item.value for item in FaultSeverity)
            raise AnalyticsValidationError(f"Invalid severity '{severity}'. Allowed: {allowed}") from exc

    def _duration_seconds_expr(self, end_col, start_col):
        dialect = self.db.bind.dialect.name if self.db.bind is not None else "unknown"
        if dialect == "sqlite":
            return (func.julianday(end_col) - func.julianday(start_col)) * 86400.0
        return func.extract("epoch", end_col - start_col)

    def _bucket_expr(self, timestamp_col, interval: str):
        if interval not in {"hour", "day"}:
            raise AnalyticsValidationError("interval must be one of: hour, day")

        dialect = self.db.bind.dialect.name if self.db.bind is not None else "unknown"
        if dialect == "sqlite":
            pattern = "%Y-%m-%d %H:00:00" if interval == "hour" else "%Y-%m-%d 00:00:00"
            return func.strftime(pattern, timestamp_col)

        return cast(func.date_trunc(interval, timestamp_col), timestamp_col.type)

    def _bucket_to_datetime(self, bucket_value: Any) -> datetime:
        if isinstance(bucket_value, datetime):
            return self._to_utc(bucket_value)
        if isinstance(bucket_value, str):
            parsed = datetime.fromisoformat(bucket_value)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed
        return datetime.now(tz=timezone.utc)

    def _normalize_period(self, *, start_time: datetime | None, end_time: datetime | None) -> tuple[datetime, datetime]:
        self._validate_range(start_time=start_time, end_time=end_time)
        end_value = self._to_utc(end_time) if end_time else datetime.now(tz=timezone.utc)
        start_value = self._to_utc(start_time) if start_time else end_value - timedelta(days=7)
        return start_value, end_value

    def _validate_range(self, *, start_time: datetime | None, end_time: datetime | None) -> None:
        if start_time and end_time and self._to_utc(start_time) > self._to_utc(end_time):
            raise AnalyticsValidationError("start_time must be earlier than or equal to end_time")

    def _to_utc(self, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def _availability_empty(self, *, charger_id: int, period_start: datetime, period_end: datetime) -> dict[str, Any]:
        return {
            "charger_id": charger_id,
            "period_start": period_start,
            "period_end": period_end,
            "reliable": False,
            "reliable_data_start": None,
            "total_monitoring_duration_seconds": 0.0,
            "uptime_duration_seconds": 0.0,
            "downtime_duration_seconds": 0.0,
            "uptime_percentage": 0.0,
            "downtime_percentage": 0.0,
            "offline_events": 0,
            "average_downtime_duration_seconds": 0.0,
            "longest_downtime_duration_seconds": 0.0,
        }
