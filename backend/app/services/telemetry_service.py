"""Business logic for telemetry persistence and analytics."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from math import ceil
from typing import Any

from sqlalchemy import Select, and_, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Charger, Telemetry
from app.schemas.telemetry import TelemetryCreate
from app.services.ai_fault_detection_service import AIFaultDetectionService
from app.services.charger_health_service import ChargerHealthService

logger = logging.getLogger(__name__)
settings = get_settings()


class TelemetryServiceError(Exception):
    """Base telemetry service exception."""


class TelemetryNotFoundError(TelemetryServiceError):
    """Raised when telemetry record cannot be found."""


class TelemetryChargerNotFoundError(TelemetryServiceError):
    """Raised when charger does not exist for telemetry operation."""


class TelemetryValidationError(TelemetryServiceError):
    """Raised when telemetry request input is invalid for business constraints."""


class TelemetryService:
    """Telemetry service layer for persistence and retrieval operations."""

    def __init__(self, db: Session):
        self.db = db
        self.health_service = ChargerHealthService(db)
        self.ai_service = AIFaultDetectionService(db)

    def create_telemetry(self, payload: TelemetryCreate, *, run_health_check: bool = True) -> Telemetry:
        charger = self.db.get(Charger, payload.charger_id)
        if charger is None:
            raise TelemetryChargerNotFoundError(f"Charger with id '{payload.charger_id}' not found")

        self._validate_simulation_ranges(payload.temperature)

        telemetry = Telemetry(
            charger_id=payload.charger_id,
            voltage=payload.voltage,
            current=payload.current,
            power_kw=payload.power_kw,
            temperature=payload.temperature,
            frequency=payload.frequency,
            energy_delivered=payload.energy_delivered,
            timestamp=self._to_utc(payload.timestamp),
        )

        self.db.add(telemetry)
        charger.last_heartbeat = telemetry.timestamp

        try:
            self.db.flush()
            if run_health_check:
                self.health_service.evaluate_charger(charger.id, latest_telemetry=telemetry)
            self._run_ai_detection(charger.id)
            self.db.commit()
            self.db.refresh(telemetry)
            logger.info("Telemetry persisted telemetry_id=%s charger_id=%s", telemetry.id, telemetry.charger_id)
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise TelemetryServiceError("Failed to persist telemetry") from exc

        return telemetry

    def bulk_create_telemetry(self, payloads: list[TelemetryCreate], *, run_health_check: bool = True) -> list[Telemetry]:
        if not payloads:
            return []

        charger_ids = sorted({payload.charger_id for payload in payloads})
        existing_ids = set(self.db.scalars(select(Charger.id).where(Charger.id.in_(charger_ids))).all())
        missing_ids = [charger_id for charger_id in charger_ids if charger_id not in existing_ids]
        if missing_ids:
            raise TelemetryChargerNotFoundError(f"Charger ids not found: {missing_ids}")

        telemetry_rows: list[Telemetry] = []
        latest_telemetry_by_charger: dict[int, Telemetry] = {}

        for payload in payloads:
            self._validate_simulation_ranges(payload.temperature)
            telemetry = Telemetry(
                charger_id=payload.charger_id,
                voltage=payload.voltage,
                current=payload.current,
                power_kw=payload.power_kw,
                temperature=payload.temperature,
                frequency=payload.frequency,
                energy_delivered=payload.energy_delivered,
                timestamp=self._to_utc(payload.timestamp),
            )
            telemetry_rows.append(telemetry)
            previous = latest_telemetry_by_charger.get(payload.charger_id)
            if previous is None or telemetry.timestamp > previous.timestamp:
                latest_telemetry_by_charger[payload.charger_id] = telemetry

        try:
            self.db.add_all(telemetry_rows)
            self.db.flush()

            chargers = {
                charger.id: charger
                for charger in self.db.scalars(select(Charger).where(Charger.id.in_(list(latest_telemetry_by_charger.keys())))).all()
            }
            for charger_id, telemetry in latest_telemetry_by_charger.items():
                chargers[charger_id].last_heartbeat = telemetry.timestamp
                if run_health_check:
                    self.health_service.evaluate_charger(charger_id, latest_telemetry=telemetry)
                self._run_ai_detection(charger_id)

            self.db.commit()
            for row in telemetry_rows:
                self.db.refresh(row)
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise TelemetryServiceError("Failed to persist telemetry batch") from exc

        logger.info("Bulk telemetry persisted count=%s chargers=%s", len(telemetry_rows), len(latest_telemetry_by_charger))
        return telemetry_rows

    def get_telemetry_by_id(self, telemetry_id: int) -> Telemetry:
        telemetry = self.db.get(Telemetry, telemetry_id)
        if telemetry is None:
            raise TelemetryNotFoundError(f"Telemetry with id '{telemetry_id}' not found")
        return telemetry

    def get_charger_telemetry(
        self,
        charger_id: int,
        *,
        page: int = 1,
        page_size: int = 10,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> dict[str, Any]:
        self._ensure_charger_exists(charger_id)
        base_query = self._telemetry_query(charger_id, start_time=start_time, end_time=end_time)

        total = self.db.scalar(select(func.count()).select_from(base_query.subquery())) or 0
        offset = (page - 1) * page_size
        items = list(self.db.scalars(base_query.order_by(Telemetry.timestamp.desc()).offset(offset).limit(page_size)).all())

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": ceil(total / page_size) if total else 0,
        }

    def get_latest_telemetry(self, charger_id: int) -> Telemetry | None:
        self._ensure_charger_exists(charger_id)
        return self.db.scalar(select(Telemetry).where(Telemetry.charger_id == charger_id).order_by(Telemetry.timestamp.desc()).limit(1))

    def get_telemetry_statistics(
        self,
        charger_id: int,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> dict[str, Any]:
        self._ensure_charger_exists(charger_id)
        query = self._telemetry_query(charger_id, start_time=start_time, end_time=end_time)
        subquery = query.subquery()

        stats = self.db.execute(
            select(
                func.coalesce(func.avg(subquery.c.voltage), 0.0),
                func.coalesce(func.avg(subquery.c.current), 0.0),
                func.coalesce(func.avg(subquery.c.power_kw), 0.0),
                func.coalesce(func.avg(subquery.c.temperature), 0.0),
                func.coalesce(func.max(subquery.c.temperature), 0.0),
                func.coalesce(func.min(subquery.c.voltage), 0.0),
                func.coalesce(func.max(subquery.c.voltage), 0.0),
                func.coalesce(func.sum(subquery.c.energy_delivered), 0.0),
                func.count(subquery.c.id),
            )
        ).one()

        return {
            "average_voltage": round(float(stats[0]), 3),
            "average_current": round(float(stats[1]), 3),
            "average_power": round(float(stats[2]), 3),
            "average_temperature": round(float(stats[3]), 3),
            "maximum_temperature": round(float(stats[4]), 3),
            "minimum_voltage": round(float(stats[5]), 3),
            "maximum_voltage": round(float(stats[6]), 3),
            "total_energy_delivered": round(float(stats[7]), 3),
            "total_records": int(stats[8]),
        }

    def get_telemetry_history(
        self,
        charger_id: int,
        *,
        start_time: datetime | None,
        end_time: datetime | None,
        interval_minutes: int | None,
    ) -> dict[str, Any]:
        self._ensure_charger_exists(charger_id)
        base = self._telemetry_query(charger_id, start_time=start_time, end_time=end_time)
        rows = list(self.db.scalars(base.order_by(Telemetry.timestamp.asc())).all())

        if not interval_minutes:
            points = [
                {
                    "timestamp": row.timestamp,
                    "average_voltage": row.voltage,
                    "average_current": row.current,
                    "average_power": row.power_kw,
                    "average_temperature": row.temperature,
                    "total_energy_delivered": row.energy_delivered,
                    "records": 1,
                }
                for row in rows
            ]
        else:
            interval_seconds = interval_minutes * 60
            buckets: dict[int, list[Telemetry]] = {}
            for row in rows:
                ts = self._to_utc(row.timestamp)
                epoch = int(ts.timestamp())
                bucket = epoch - (epoch % interval_seconds)
                buckets.setdefault(bucket, []).append(row)

            points = []
            for bucket in sorted(buckets.keys()):
                batch = buckets[bucket]
                records = len(batch)
                points.append(
                    {
                        "timestamp": datetime.fromtimestamp(bucket, tz=timezone.utc),
                        "average_voltage": round(sum(item.voltage for item in batch) / records, 3),
                        "average_current": round(sum(item.current for item in batch) / records, 3),
                        "average_power": round(sum(item.power_kw for item in batch) / records, 3),
                        "average_temperature": round(sum(item.temperature for item in batch) / records, 3),
                        "total_energy_delivered": round(sum(item.energy_delivered for item in batch), 3),
                        "records": records,
                    }
                )

        return {
            "charger_id": charger_id,
            "start_time": start_time,
            "end_time": end_time,
            "interval_minutes": interval_minutes,
            "points": points,
        }

    def _telemetry_query(
        self,
        charger_id: int,
        *,
        start_time: datetime | None,
        end_time: datetime | None,
    ) -> Select[tuple[Telemetry]]:
        filters = [Telemetry.charger_id == charger_id]
        if start_time:
            filters.append(Telemetry.timestamp >= self._to_utc(start_time))
        if end_time:
            filters.append(Telemetry.timestamp <= self._to_utc(end_time))
        return select(Telemetry).where(and_(*filters))

    def _ensure_charger_exists(self, charger_id: int) -> None:
        if self.db.get(Charger, charger_id) is None:
            raise TelemetryChargerNotFoundError(f"Charger with id '{charger_id}' not found")

    def _validate_simulation_ranges(self, temperature: float) -> None:
        if temperature < settings.TELEMETRY_TEMP_MIN_C or temperature > settings.TELEMETRY_TEMP_MAX_C:
            raise TelemetryValidationError(
                f"Temperature out of simulation range [{settings.TELEMETRY_TEMP_MIN_C}, {settings.TELEMETRY_TEMP_MAX_C}]"
            )

    def _to_utc(self, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def _run_ai_detection(self, charger_id: int) -> None:
        try:
            with self.db.begin_nested():
                self.ai_service.analyze_charger(charger_id, persist_faults=True)
        except Exception as exc:
            logger.warning("AI detection skipped for charger_id=%s reason=%s", charger_id, str(exc))
