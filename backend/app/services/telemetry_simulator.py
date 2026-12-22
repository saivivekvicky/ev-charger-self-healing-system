"""Managed telemetry simulation engine for EV chargers."""

from __future__ import annotations

import asyncio
import logging
import math
import random
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.database import SessionLocal
from app.models import Charger
from app.schemas.simulator import SimulationStatusResponse
from app.schemas.telemetry import TelemetryCreate
from app.services.fault_injection_service import FaultInjectionService
from app.services.telemetry_service import TelemetryService

logger = logging.getLogger(__name__)
settings = get_settings()


class TelemetrySimulatorError(Exception):
    """Base simulation engine error."""


class TelemetrySimulatorAlreadyRunningError(TelemetrySimulatorError):
    """Raised when simulation start is requested while already running."""


class TelemetrySimulatorNotRunningError(TelemetrySimulatorError):
    """Raised when stop is requested while simulator is not running."""


class TelemetrySimulatorEngine:
    """Asynchronous background telemetry simulation engine."""

    def __init__(
        self,
        *,
        fault_service: FaultInjectionService,
        session_factory: sessionmaker[Session] = SessionLocal,
        random_seed: int | None = None,
    ) -> None:
        self._fault_service = fault_service
        self._session_factory = session_factory
        self._rng = random.Random(random_seed if random_seed is not None else settings.SIMULATION_RANDOM_SEED)

        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._stop_event = asyncio.Event()

        self._is_running = False
        self._interval_seconds = settings.SIMULATION_DEFAULT_INTERVAL_SECONDS
        self._selected_chargers: set[int] | None = None

        self._total_chargers_monitored = 0
        self._total_readings_generated = 0
        self._last_simulation_time: datetime | None = None

    def configure(self, *, session_factory: sessionmaker[Session] | None = None, random_seed: int | None = None) -> None:
        if session_factory is not None:
            self._session_factory = session_factory
        if random_seed is not None:
            self._rng.seed(random_seed)

    async def start(self, *, interval_seconds: int, charger_ids: list[int] | None = None) -> dict[str, Any]:
        async with self._lock:
            if self._is_running:
                raise TelemetrySimulatorAlreadyRunningError("Telemetry simulation is already running")

            if interval_seconds < settings.SIMULATION_MIN_INTERVAL_SECONDS or interval_seconds > settings.SIMULATION_MAX_INTERVAL_SECONDS:
                raise TelemetrySimulatorError(
                    f"interval_seconds must be between {settings.SIMULATION_MIN_INTERVAL_SECONDS} and {settings.SIMULATION_MAX_INTERVAL_SECONDS}"
                )

            self._interval_seconds = interval_seconds
            self._selected_chargers = set(charger_ids) if charger_ids else None
            self._is_running = True
            self._stop_event = asyncio.Event()
            self._task = asyncio.create_task(self._run_loop(), name="telemetry-simulator")

        logger.info(
            "Simulation started interval_seconds=%s selected_chargers=%s",
            interval_seconds,
            sorted(self._selected_chargers) if self._selected_chargers else "ALL",
        )
        return self.status()

    async def stop(self) -> dict[str, Any]:
        async with self._lock:
            if not self._is_running:
                raise TelemetrySimulatorNotRunningError("Telemetry simulation is not running")

            self._is_running = False
            self._stop_event.set()
            task = self._task
            self._task = None

        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        logger.info("Simulation stopped")
        return self.status()

    async def shutdown(self) -> None:
        if self._is_running:
            try:
                await self.stop()
            except TelemetrySimulatorError:
                return

    def status(self) -> dict[str, Any]:
        return SimulationStatusResponse(
            is_running=self._is_running,
            simulation_interval_seconds=self._interval_seconds,
            total_chargers_monitored=self._total_chargers_monitored,
            total_readings_generated=self._total_readings_generated,
            last_simulation_time=self._last_simulation_time,
        ).model_dump()

    async def run_single_cycle(self) -> dict[str, int]:
        generated = 0
        monitored = 0

        db = self._session_factory()
        try:
            charger_query = select(Charger)
            if self._selected_chargers:
                charger_query = charger_query.where(Charger.id.in_(self._selected_chargers))

            chargers = list(db.scalars(charger_query).all())
            monitored = len(chargers)
            telemetry_service = TelemetryService(db)

            for charger in chargers:
                try:
                    payload = self._build_payload(charger)
                    mutated = self._fault_service.apply_fault_mutation(
                        charger_id=charger.id,
                        voltage=payload.voltage,
                        current=payload.current,
                        power_kw=payload.power_kw,
                        temperature=payload.temperature,
                        frequency=payload.frequency,
                        rng=self._rng,
                    )

                    if bool(mutated["skip_telemetry"]):
                        logger.info("Simulation heartbeat suppressed charger_id=%s due to communication fault", charger.id)
                        continue

                    telemetry_service.create_telemetry(
                        TelemetryCreate(
                            charger_id=payload.charger_id,
                            voltage=float(mutated["voltage"]),
                            current=float(mutated["current"]),
                            power_kw=float(mutated["power_kw"]),
                            temperature=float(mutated["temperature"]),
                            frequency=float(mutated["frequency"]),
                            energy_delivered=payload.energy_delivered,
                            timestamp=payload.timestamp,
                        )
                    )
                    generated += 1
                    logger.info("Telemetry generated charger_id=%s", charger.id)
                except Exception as exc:
                    logger.exception("Simulation error for charger_id=%s: %s", charger.id, str(exc))
                    db.rollback()
                    continue

            self._total_chargers_monitored = monitored
            self._total_readings_generated += generated
            self._last_simulation_time = datetime.now(tz=timezone.utc)
            return {"monitored": monitored, "generated": generated}
        finally:
            db.close()

    async def _run_loop(self) -> None:
        try:
            while not self._stop_event.is_set():
                await self.run_single_cycle()
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=self._interval_seconds)
                except TimeoutError:
                    continue
        except asyncio.CancelledError:
            pass
        finally:
            self._is_running = False

    def _build_payload(self, charger: Charger) -> TelemetryCreate:
        if charger.maximum_power_kw <= 0:
            raise TelemetrySimulatorError(f"Invalid maximum_power_kw for charger_id={charger.id}")

        now = datetime.now(tz=timezone.utc)
        is_ac = "AC" in charger.charger_type.upper()
        if is_ac:
            nominal_voltage = 415.0
            voltage_variation = self._rng.uniform(-0.04, 0.04)
            voltage = nominal_voltage * (1 + voltage_variation)
            utilization = self._rng.uniform(0.35, 0.95)
            power_kw = charger.maximum_power_kw * utilization
            current = (power_kw * 1000) / (math.sqrt(3) * voltage)
            frequency = 50.0 + self._rng.uniform(-0.2, 0.2)
        else:
            nominal_voltage = 750.0
            voltage_variation = self._rng.uniform(-0.06, 0.06)
            voltage = nominal_voltage * (1 + voltage_variation)
            utilization = self._rng.uniform(0.3, 0.95)
            power_kw = charger.maximum_power_kw * utilization
            current = (power_kw * 1000) / max(voltage, 1)
            frequency = 1.0

        ambient = self._rng.uniform(28.0, 40.0)
        thermal_rise = power_kw / max(charger.maximum_power_kw, 1) * self._rng.uniform(12.0, 24.0)
        temperature = ambient + thermal_rise

        energy_increment = power_kw * (self._interval_seconds / 3600)

        return TelemetryCreate(
            charger_id=charger.id,
            voltage=round(voltage, 3),
            current=round(current, 3),
            power_kw=round(power_kw, 3),
            temperature=round(temperature, 3),
            frequency=round(frequency, 3),
            energy_delivered=round(max(energy_increment, 0.0), 5),
            timestamp=now,
        )


fault_injection_service = FaultInjectionService()
telemetry_simulator_engine = TelemetrySimulatorEngine(fault_service=fault_injection_service)


def get_fault_injection_service() -> FaultInjectionService:
    return fault_injection_service


def get_telemetry_simulator() -> TelemetrySimulatorEngine:
    return telemetry_simulator_engine
