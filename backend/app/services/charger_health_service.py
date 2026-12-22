"""Deterministic charger health scoring and status evaluation logic."""

from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Charger, ChargerStatus, ChargerStatusHistory, RecoveryAction, RecoveryStatus, Telemetry

logger = logging.getLogger(__name__)
settings = get_settings()


class ChargerHealthServiceError(Exception):
    """Base charger health service exception."""


class ChargerHealthService:
    """Service for explainable charger health evaluation."""

    def __init__(self, db: Session):
        self.db = db

    def evaluate_charger(self, charger_id: int, latest_telemetry: Telemetry | None = None) -> Charger:
        charger = self.db.get(Charger, charger_id)
        if charger is None:
            raise ChargerHealthServiceError(f"Charger with id '{charger_id}' not found")

        active_recovery = self._has_active_recovery_workflow(charger_id)
        telemetry = latest_telemetry or self._get_latest_telemetry(charger_id)
        now = datetime.now(tz=timezone.utc)

        if telemetry is None:
            return self._apply_health(charger, 0.0, ChargerStatus.RECOVERING if active_recovery else ChargerStatus.OFFLINE)

        telemetry_timestamp = self._to_utc(telemetry.timestamp)
        heartbeat_age = now - telemetry_timestamp

        if heartbeat_age > timedelta(seconds=settings.HEALTH_HEARTBEAT_TIMEOUT_SECONDS):
            target_status = ChargerStatus.RECOVERING if active_recovery else ChargerStatus.OFFLINE
            return self._apply_health(charger, 20.0 if active_recovery else 0.0, target_status)

        score = 100.0
        warning = False
        critical = False

        if telemetry.temperature >= settings.HEALTH_TEMP_CRITICAL_C:
            score -= 40
            critical = True
        elif telemetry.temperature >= settings.HEALTH_TEMP_WARNING_C:
            score -= 20
            warning = True

        nominal_voltage = self._nominal_voltage_for_charger(charger)
        voltage_deviation = abs(telemetry.voltage - nominal_voltage) / nominal_voltage
        if voltage_deviation >= settings.HEALTH_VOLTAGE_CRITICAL_DEVIATION:
            score -= 30
            critical = True
        elif voltage_deviation >= settings.HEALTH_VOLTAGE_WARNING_DEVIATION:
            score -= 15
            warning = True

        expected_current = self._expected_current(charger, nominal_voltage)
        if telemetry.current >= expected_current * 1.5:
            score -= 30
            critical = True
        elif telemetry.current >= expected_current * 1.2:
            score -= 12
            warning = True

        if telemetry.power_kw > charger.maximum_power_kw * 1.15:
            score -= 30
            critical = True
        elif telemetry.power_kw > charger.maximum_power_kw * 1.05:
            score -= 12
            warning = True

        power_fluctuation = self._power_fluctuation(charger_id, telemetry.power_kw)
        if power_fluctuation >= settings.HEALTH_POWER_CRITICAL_FLUCTUATION_PERCENT:
            score -= 25
            critical = True
        elif power_fluctuation >= settings.HEALTH_POWER_WARNING_FLUCTUATION_PERCENT:
            score -= 10
            warning = True

        score = max(0.0, min(100.0, score))

        if active_recovery:
            target_status = ChargerStatus.RECOVERING
        elif critical:
            target_status = ChargerStatus.FAULTY
        elif warning:
            target_status = ChargerStatus.WARNING
        else:
            target_status = ChargerStatus.ONLINE

        return self._apply_health(charger, score, target_status)

    def _apply_health(self, charger: Charger, score: float, target_status: ChargerStatus) -> Charger:
        old_status = charger.status
        old_score = charger.health_score

        charger.health_score = round(score, 2)
        if charger.status != ChargerStatus.RECOVERING or target_status == ChargerStatus.RECOVERING:
            charger.status = target_status

        if old_status != charger.status:
            self.db.add(
                ChargerStatusHistory(
                    charger_id=charger.id,
                    status=charger.status,
                    source="HEALTH_EVAL",
                )
            )

        if old_status != charger.status or abs(old_score - charger.health_score) >= 0.01:
            logger.info(
                "Charger health changed charger_id=%s status=%s->%s score=%.2f->%.2f",
                charger.id,
                old_status.value if isinstance(old_status, ChargerStatus) else old_status,
                charger.status.value,
                old_score,
                charger.health_score,
            )

        if old_status != charger.status:
            try:
                from app.services.alert_service import AlertService

                AlertService(self.db).handle_charger_health_transition(
                    charger_id=charger.id,
                    old_status=old_status,
                    new_status=charger.status,
                    health_score=charger.health_score,
                )
            except Exception as exc:
                logger.warning("Health alert integration skipped charger_id=%s reason=%s", charger.id, str(exc))

        return charger

    def _has_active_recovery_workflow(self, charger_id: int) -> bool:
        active_count = self.db.scalar(
            select(func.count()).select_from(RecoveryAction).where(
                RecoveryAction.charger_id == charger_id,
                RecoveryAction.status.in_([RecoveryStatus.PENDING, RecoveryStatus.IN_PROGRESS]),
            )
        )
        return bool(active_count)

    def _get_latest_telemetry(self, charger_id: int) -> Telemetry | None:
        return self.db.scalar(select(Telemetry).where(Telemetry.charger_id == charger_id).order_by(Telemetry.timestamp.desc()).limit(1))

    def _power_fluctuation(self, charger_id: int, latest_power: float) -> float:
        recent = list(
            self.db.scalars(
                select(Telemetry.power_kw)
                .where(Telemetry.charger_id == charger_id)
                .order_by(Telemetry.timestamp.desc())
                .limit(6)
            ).all()
        )

        if len(recent) < 2:
            return 0.0

        baseline = sum(recent[1:]) / max(len(recent[1:]), 1)
        if baseline <= 0:
            return 0.0

        return abs(latest_power - baseline) / baseline

    def _nominal_voltage_for_charger(self, charger: Charger) -> float:
        if "AC" in charger.charger_type.upper():
            return 415.0
        if "DC" in charger.charger_type.upper():
            return 750.0
        return settings.HEALTH_VOLTAGE_NOMINAL

    def _expected_current(self, charger: Charger, voltage: float) -> float:
        maximum_power_w = max(charger.maximum_power_kw, 1.0) * 1000
        if "AC" in charger.charger_type.upper():
            return maximum_power_w / (math.sqrt(3) * voltage)
        return maximum_power_w / voltage

    def _to_utc(self, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
