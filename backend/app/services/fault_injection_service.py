"""Fault injection service for telemetry simulation scenarios."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import random

from sqlalchemy.orm import Session

from app.models import Charger
from app.schemas.simulator import FaultSeverityInput, InjectFaultRequest, InjectedFaultResponse, SimulatedFaultType

logger = logging.getLogger(__name__)


@dataclass
class ActiveSimulatedFault:
    charger_id: int
    fault_type: SimulatedFaultType
    severity: FaultSeverityInput
    duration_seconds: int
    started_at: datetime
    expires_at: datetime


class FaultInjectionServiceError(Exception):
    """Base fault injection service exception."""


class FaultInjectionService:
    """In-memory simulation fault registry and mutation logic."""

    def __init__(self) -> None:
        self._active_faults: dict[int, ActiveSimulatedFault] = {}

    def inject_fault(self, db: Session, request: InjectFaultRequest) -> InjectedFaultResponse:
        charger = db.get(Charger, request.charger_id)
        if charger is None:
            raise FaultInjectionServiceError(f"Charger with id '{request.charger_id}' not found")

        started_at = datetime.now(tz=timezone.utc)
        active = ActiveSimulatedFault(
            charger_id=request.charger_id,
            fault_type=request.fault_type,
            severity=request.severity,
            duration_seconds=request.duration_seconds,
            started_at=started_at,
            expires_at=started_at + timedelta(seconds=request.duration_seconds),
        )
        self._active_faults[request.charger_id] = active

        logger.info(
            "Simulated fault injected charger_id=%s type=%s severity=%s duration_seconds=%s",
            request.charger_id,
            request.fault_type.value,
            request.severity.value,
            request.duration_seconds,
        )

        return InjectedFaultResponse(**active.__dict__)

    def clear_fault(self, charger_id: int) -> bool:
        removed = self._active_faults.pop(charger_id, None)
        if removed:
            logger.info("Simulated fault cleared charger_id=%s type=%s", charger_id, removed.fault_type.value)
        return removed is not None

    def get_active_faults(self) -> list[InjectedFaultResponse]:
        self._cleanup_expired_faults()
        return [InjectedFaultResponse(**fault.__dict__) for fault in self._active_faults.values()]

    def apply_fault_mutation(
        self,
        *,
        charger_id: int,
        voltage: float,
        current: float,
        power_kw: float,
        temperature: float,
        frequency: float,
        rng: random.Random,
    ) -> dict[str, float | bool]:
        self._cleanup_expired_faults()
        active = self._active_faults.get(charger_id)
        if active is None:
            return {
                "voltage": voltage,
                "current": current,
                "power_kw": power_kw,
                "temperature": temperature,
                "frequency": frequency,
                "skip_telemetry": False,
            }

        severity_factor = {
            FaultSeverityInput.LOW: 1.0,
            FaultSeverityInput.MEDIUM: 1.4,
            FaultSeverityInput.HIGH: 1.8,
            FaultSeverityInput.CRITICAL: 2.2,
        }[active.severity]

        if active.fault_type == SimulatedFaultType.COMMUNICATION_FAILURE:
            return {
                "voltage": voltage,
                "current": current,
                "power_kw": power_kw,
                "temperature": temperature,
                "frequency": frequency,
                "skip_telemetry": True,
            }

        if active.fault_type == SimulatedFaultType.OVERHEATING:
            temperature += 18 * severity_factor

        elif active.fault_type == SimulatedFaultType.LOW_VOLTAGE:
            voltage *= max(0.45, 1 - (0.12 * severity_factor))

        elif active.fault_type == SimulatedFaultType.OVERCURRENT:
            current *= 1 + (0.2 * severity_factor)
            power_kw = (voltage * current) / 1000

        elif active.fault_type == SimulatedFaultType.POWER_FLUCTUATION:
            swing = rng.uniform(-0.2, 0.2) * severity_factor
            power_kw *= max(0.05, 1 + swing)
            current = (power_kw * 1000) / max(voltage, 1)

        return {
            "voltage": max(voltage, 1.0),
            "current": max(current, 0.0),
            "power_kw": max(power_kw, 0.0),
            "temperature": temperature,
            "frequency": max(frequency, 0.1),
            "skip_telemetry": False,
        }

    def _cleanup_expired_faults(self) -> None:
        now = datetime.now(tz=timezone.utc)
        expired_ids = [charger_id for charger_id, fault in self._active_faults.items() if fault.expires_at <= now]
        for charger_id in expired_ids:
            expired = self._active_faults.pop(charger_id)
            logger.info("Simulated fault expired charger_id=%s type=%s", charger_id, expired.fault_type.value)
