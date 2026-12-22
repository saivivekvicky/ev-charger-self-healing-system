"""Automated self-healing recovery execution and verification service."""

from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    Charger,
    Fault,
    FaultStatus,
    RecoveryAction,
    RecoveryStatus,
    Telemetry,
)
from app.services.charger_health_service import ChargerHealthService
from app.services.recovery_strategy_service import RecoveryStrategy, RecoveryStrategyNotFoundError, RecoveryStrategyService

logger = logging.getLogger(__name__)
settings = get_settings()


class RecoveryServiceError(Exception):
    """Base recovery service exception."""


class RecoveryFaultNotFoundError(RecoveryServiceError):
    """Raised when requested fault cannot be found."""


class RecoveryActionNotFoundError(RecoveryServiceError):
    """Raised when requested recovery action cannot be found."""


class RecoveryConflictError(RecoveryServiceError):
    """Raised when duplicate active recovery exists for a charger."""


class RecoveryRetryLimitError(RecoveryServiceError):
    """Raised when recovery retry limit has been exhausted."""


class RecoveryUnsupportedFaultError(RecoveryServiceError):
    """Raised when fault type is not supported by recovery strategies."""


class RecoveryExecutionService:
    """Execute simulated recovery flows and verify fault clearance."""

    def __init__(self, db: Session):
        self.db = db
        self.strategy_service = RecoveryStrategyService()
        self.health_service = ChargerHealthService(db)

    def execute_recovery_for_fault(
        self,
        fault_id: int,
        *,
        trigger_source: str = "MANUAL",
        auto_commit: bool = True,
    ) -> RecoveryAction:
        fault = self.db.get(Fault, fault_id)
        if fault is None:
            raise RecoveryFaultNotFoundError(f"Fault with id '{fault_id}' not found")

        if fault.status == FaultStatus.RESOLVED:
            raise RecoveryServiceError(f"Fault with id '{fault_id}' is already resolved")

        if self._has_active_recovery_for_charger(fault.charger_id):
            raise RecoveryConflictError(f"Active recovery already in progress for charger '{fault.charger_id}'")

        max_retries = settings.RECOVERY_MAX_RETRIES
        existing_attempts = int(
            self.db.scalar(select(func.count()).select_from(RecoveryAction).where(RecoveryAction.fault_id == fault.id)) or 0
        )
        if existing_attempts >= max_retries:
            raise RecoveryRetryLimitError(
                f"Recovery retry limit reached for fault '{fault.id}' ({existing_attempts}/{max_retries})"
            )

        last_action: RecoveryAction | None = None
        for attempt_number in range(existing_attempts + 1, max_retries + 1):
            strategy = self._select_strategy(fault)
            action = RecoveryAction(
                charger_id=fault.charger_id,
                fault_id=fault.id,
                action_type=strategy.action_type,
                description=strategy.description,
                attempt_number=attempt_number,
                retry_count=attempt_number - 1,
                max_retries=max_retries,
                status=RecoveryStatus.PENDING,
                verification_result=None,
                execution_message=None,
                error_details=None,
                trigger_source=trigger_source,
                timeout_seconds=strategy.timeout_seconds,
            )
            self.db.add(action)
            self.db.flush()

            logger.info(
                "Recovery triggered action_id=%s charger_id=%s fault_id=%s strategy=%s attempt=%s/%s trigger=%s",
                action.id,
                action.charger_id,
                action.fault_id,
                action.action_type,
                attempt_number,
                max_retries,
                trigger_source,
            )

            self._run_recovery_attempt(action=action, fault=fault, strategy=strategy)
            self.db.flush()
            last_action = action

            if action.status == RecoveryStatus.SUCCESS:
                break

        try:
            self.health_service.evaluate_charger(fault.charger_id)
        except Exception as exc:
            logger.warning("Recovery post-health evaluation skipped charger_id=%s reason=%s", fault.charger_id, str(exc))

        if last_action is None:
            raise RecoveryServiceError("Recovery execution failed to create action records")

        self._emit_recovery_alerts(last_action)

        if auto_commit:
            try:
                self.db.commit()
                self.db.refresh(last_action)
                return last_action
            except SQLAlchemyError as exc:
                self.db.rollback()
                raise RecoveryServiceError("Failed to execute recovery workflow") from exc

        self.db.flush()
        return last_action

    def get_action_by_id(self, action_id: int) -> RecoveryAction:
        action = self.db.get(RecoveryAction, action_id)
        if action is None:
            raise RecoveryActionNotFoundError(f"Recovery action with id '{action_id}' not found")
        return action

    def list_actions(
        self,
        *,
        charger_id: int | None,
        fault_id: int | None,
        status: str | None,
    ) -> list[RecoveryAction]:
        query = select(RecoveryAction)
        filters = []

        if charger_id is not None:
            filters.append(RecoveryAction.charger_id == charger_id)
        if fault_id is not None:
            filters.append(RecoveryAction.fault_id == fault_id)
        if status is not None:
            filters.append(RecoveryAction.status == RecoveryStatus(status))

        if filters:
            query = query.where(and_(*filters))

        return list(self.db.scalars(query.order_by(RecoveryAction.started_at.desc(), RecoveryAction.id.desc())).all())

    def get_charger_history(self, charger_id: int) -> list[RecoveryAction]:
        charger = self.db.get(Charger, charger_id)
        if charger is None:
            raise RecoveryServiceError(f"Charger with id '{charger_id}' not found")

        return list(
            self.db.scalars(
                select(RecoveryAction)
                .where(RecoveryAction.charger_id == charger_id)
                .order_by(RecoveryAction.started_at.desc(), RecoveryAction.id.desc())
            ).all()
        )

    def verify_action(self, action_id: int, *, auto_commit: bool = True) -> RecoveryAction:
        action = self.get_action_by_id(action_id)
        fault = self.db.get(Fault, action.fault_id)
        if fault is None:
            raise RecoveryFaultNotFoundError(f"Fault with id '{action.fault_id}' not found")

        logger.info("Recovery verification started action_id=%s fault_id=%s", action.id, fault.id)
        passed, detail = self._verify_fault_condition(fault)

        action.verification_result = passed
        action.completed_at = datetime.now(tz=timezone.utc)
        action.execution_message = detail

        if passed:
            action.status = RecoveryStatus.SUCCESS
            action.result = "manual_verification_passed"
            fault.status = FaultStatus.RESOLVED
            fault.resolved_at = datetime.now(tz=timezone.utc)
            fault.normal_readings_count = settings.AI_FAULT_CLEARANCE_READINGS
            logger.info("Recovery verification passed action_id=%s fault_id=%s", action.id, fault.id)
            self._emit_recovery_alerts(action)
        else:
            action.status = RecoveryStatus.FAILED
            action.result = "manual_verification_failed"
            logger.info("Recovery verification failed action_id=%s fault_id=%s", action.id, fault.id)
            self._emit_recovery_alerts(action)

        try:
            self.health_service.evaluate_charger(action.charger_id)
        except Exception as exc:
            logger.warning("Recovery verify post-health update skipped charger_id=%s reason=%s", action.charger_id, str(exc))

        if auto_commit:
            try:
                self.db.commit()
                self.db.refresh(action)
                return action
            except SQLAlchemyError as exc:
                self.db.rollback()
                raise RecoveryServiceError("Failed to verify recovery action") from exc

        self.db.flush()
        return action

    def _select_strategy(self, fault: Fault) -> RecoveryStrategy:
        try:
            strategy = self.strategy_service.select(
                fault_type=fault.fault_type,
                severity=fault.severity.value if hasattr(fault.severity, "value") else str(fault.severity),
                timeout_seconds=settings.RECOVERY_TIMEOUT_SECONDS,
            )
            logger.info(
                "Recovery strategy selected fault_id=%s fault_type=%s strategy=%s",
                fault.id,
                fault.fault_type,
                strategy.action_type,
            )
            return strategy
        except RecoveryStrategyNotFoundError as exc:
            raise RecoveryUnsupportedFaultError(str(exc)) from exc

    def _run_recovery_attempt(self, *, action: RecoveryAction, fault: Fault, strategy: RecoveryStrategy) -> None:
        action.status = RecoveryStatus.IN_PROGRESS
        action.started_at = datetime.now(tz=timezone.utc)
        logger.info(
            "Recovery started action_id=%s charger_id=%s fault_id=%s strategy=%s",
            action.id,
            action.charger_id,
            action.fault_id,
            strategy.action_type,
        )

        message = self._simulate_strategy(action=action, fault=fault, strategy=strategy)
        passed, verification_detail = self._verify_fault_condition(fault)

        action.verification_result = passed
        action.execution_message = f"{message} | {verification_detail}"
        action.completed_at = datetime.now(tz=timezone.utc)

        if passed:
            action.status = RecoveryStatus.SUCCESS
            action.result = "verification_passed"
            action.error_details = None
            fault.status = FaultStatus.RESOLVED
            fault.resolved_at = datetime.now(tz=timezone.utc)
            fault.normal_readings_count = settings.AI_FAULT_CLEARANCE_READINGS
            logger.info("Recovery completed action_id=%s status=SUCCESS", action.id)
            return

        action.status = RecoveryStatus.FAILED
        action.result = "verification_failed"
        action.error_details = "Fault condition persists after simulated recovery"
        logger.warning(
            "Recovery attempt failed action_id=%s fault_id=%s attempt=%s/%s",
            action.id,
            action.fault_id,
            action.attempt_number,
            action.max_retries,
        )

    def _simulate_strategy(self, *, action: RecoveryAction, fault: Fault, strategy: RecoveryStrategy) -> str:
        from app.services.telemetry_simulator import get_fault_injection_service

        fault_cleared = get_fault_injection_service().clear_fault(action.charger_id)
        injected_rows = self._inject_recovery_telemetry(fault=fault)
        clearance_suffix = "active simulated fault cleared" if fault_cleared else "no active simulated fault"
        return (
            f"Simulated {strategy.action_type} for charger {action.charger_id} "
            f"on fault {fault.fault_type} (attempt {action.attempt_number}/{action.max_retries}); "
            f"{clearance_suffix}; recovery_telemetry_rows={injected_rows}."
        )

    def _inject_recovery_telemetry(self, *, fault: Fault) -> int:
        charger = self.db.get(Charger, fault.charger_id)
        if charger is None:
            return 0

        latest = self.db.scalar(
            select(Telemetry).where(Telemetry.charger_id == charger.id).order_by(Telemetry.timestamp.desc()).limit(1)
        )

        nominal_voltage = self._nominal_voltage_for_charger(charger)
        base_voltage = latest.voltage if latest else nominal_voltage
        base_frequency = latest.frequency if latest else (50.0 if "AC" in charger.charger_type.upper() else 1.0)
        base_energy = latest.energy_delivered if latest else 0.0
        timestamp = datetime.now(tz=timezone.utc)
        inserted = 0

        def append_row(*, voltage: float, current: float, power_kw: float, temperature: float, frequency: float) -> None:
            nonlocal inserted
            row = Telemetry(
                charger_id=charger.id,
                voltage=round(max(voltage, 1.0), 3),
                current=round(max(current, 0.0), 3),
                power_kw=round(max(power_kw, 0.0), 3),
                temperature=round(temperature, 3),
                frequency=round(max(frequency, 0.1), 3),
                energy_delivered=round(base_energy + (inserted * 0.01), 5),
                timestamp=timestamp + timedelta(milliseconds=inserted),
            )
            self.db.add(row)
            inserted += 1

        if fault.fault_type == "OVERHEATING":
            safe_temperature = min(settings.HEALTH_TEMP_WARNING_C - 5.0, 45.0)
            safe_power = min(charger.maximum_power_kw * 0.45, max((latest.power_kw if latest else 20.0) * 0.6, 8.0))
            safe_current = self._expected_current(charger, nominal_voltage) * 0.55
            append_row(
                voltage=base_voltage,
                current=safe_current,
                power_kw=safe_power,
                temperature=safe_temperature,
                frequency=base_frequency,
            )

        elif fault.fault_type == "LOW_VOLTAGE":
            threshold = nominal_voltage * (1 - settings.HEALTH_VOLTAGE_WARNING_DEVIATION)
            stabilized_voltage = max(threshold + 8.0, nominal_voltage * 0.98)
            safe_power = min(charger.maximum_power_kw * 0.55, max(latest.power_kw if latest else 25.0, 10.0))
            safe_current = self._expected_current(charger, stabilized_voltage) * 0.8
            append_row(
                voltage=stabilized_voltage,
                current=safe_current,
                power_kw=safe_power,
                temperature=(latest.temperature if latest else 35.0),
                frequency=base_frequency,
            )

        elif fault.fault_type == "OVERCURRENT":
            safe_voltage = max(base_voltage, nominal_voltage * 0.95)
            safe_power = min(charger.maximum_power_kw * 0.75, max((latest.power_kw if latest else 30.0) * 0.7, 10.0))
            safe_current = self._expected_current(charger, safe_voltage) * 0.9
            append_row(
                voltage=safe_voltage,
                current=safe_current,
                power_kw=safe_power,
                temperature=(latest.temperature if latest else 36.0),
                frequency=base_frequency,
            )

        elif fault.fault_type == "COMMUNICATION_FAILURE":
            safe_voltage = max(base_voltage, nominal_voltage * 0.95)
            safe_power = min(charger.maximum_power_kw * 0.5, max((latest.power_kw if latest else 20.0), 8.0))
            safe_current = self._expected_current(charger, safe_voltage) * 0.7
            append_row(
                voltage=safe_voltage,
                current=safe_current,
                power_kw=safe_power,
                temperature=(latest.temperature if latest else 34.0),
                frequency=base_frequency,
            )

        elif fault.fault_type == "POWER_FLUCTUATION":
            stable_voltage = max(base_voltage, nominal_voltage * 0.96)
            stable_power = min(charger.maximum_power_kw * 0.55, max((latest.power_kw if latest else 25.0), 12.0))
            stable_current = self._expected_current(charger, stable_voltage) * 0.85
            for _ in range(6):
                append_row(
                    voltage=stable_voltage,
                    current=stable_current,
                    power_kw=stable_power,
                    temperature=(latest.temperature if latest else 35.0),
                    frequency=base_frequency,
                )

        if inserted:
            charger.last_heartbeat = timestamp

        return inserted

    def _verify_fault_condition(self, fault: Fault) -> tuple[bool, str]:
        charger = self.db.get(Charger, fault.charger_id)
        if charger is None:
            return False, "Verification failed: charger not found"

        latest = self.db.scalar(
            select(Telemetry).where(Telemetry.charger_id == charger.id).order_by(Telemetry.timestamp.desc()).limit(1)
        )
        if latest is None:
            return False, "Verification failed: no telemetry available"

        now = datetime.now(tz=timezone.utc)
        latest_ts = self._to_utc(latest.timestamp)

        if fault.fault_type == "OVERHEATING":
            ok = latest.temperature < settings.HEALTH_TEMP_WARNING_C
            return ok, f"temperature={latest.temperature:.2f}C threshold<{settings.HEALTH_TEMP_WARNING_C:.2f}C"

        if fault.fault_type == "LOW_VOLTAGE":
            nominal = self._nominal_voltage_for_charger(charger)
            threshold = nominal * (1 - settings.HEALTH_VOLTAGE_WARNING_DEVIATION)
            ok = latest.voltage >= threshold
            return ok, f"voltage={latest.voltage:.2f}V threshold>={threshold:.2f}V"

        if fault.fault_type == "OVERCURRENT":
            nominal = self._nominal_voltage_for_charger(charger)
            expected_current = self._expected_current(charger, nominal)
            current_ok = latest.current <= expected_current * 1.15
            power_ok = latest.power_kw <= charger.maximum_power_kw * 1.05
            ok = current_ok and power_ok
            return ok, (
                f"current={latest.current:.2f}A limit<={expected_current * 1.15:.2f}A, "
                f"power={latest.power_kw:.2f}kW limit<={charger.maximum_power_kw * 1.05:.2f}kW"
            )

        if fault.fault_type == "COMMUNICATION_FAILURE":
            age_seconds = max((now - latest_ts).total_seconds(), 0.0)
            ok = age_seconds <= settings.HEALTH_HEARTBEAT_TIMEOUT_SECONDS
            return ok, f"heartbeat_age={age_seconds:.2f}s threshold<={settings.HEALTH_HEARTBEAT_TIMEOUT_SECONDS}s"

        if fault.fault_type == "POWER_FLUCTUATION":
            fluctuation = self._power_fluctuation(charger.id, latest.power_kw)
            ok = fluctuation < settings.HEALTH_POWER_WARNING_FLUCTUATION_PERCENT
            return ok, (
                f"fluctuation={fluctuation:.3f} "
                f"threshold<{settings.HEALTH_POWER_WARNING_FLUCTUATION_PERCENT:.3f}"
            )

        return False, f"Verification unavailable for unsupported fault type '{fault.fault_type}'"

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

    def _has_active_recovery_for_charger(self, charger_id: int) -> bool:
        active_count = int(
            self.db.scalar(
                select(func.count()).select_from(RecoveryAction).where(
                    RecoveryAction.charger_id == charger_id,
                    RecoveryAction.status.in_([RecoveryStatus.PENDING, RecoveryStatus.IN_PROGRESS]),
                )
            )
            or 0
        )
        return active_count > 0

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

    def _emit_recovery_alerts(self, action: RecoveryAction) -> None:
        try:
            from app.services.alert_service import AlertService

            alert_service = AlertService(self.db)
            if action.status == RecoveryStatus.SUCCESS and action.verification_result is True:
                alert_service.handle_recovery_success(action)
                fault = self.db.get(Fault, action.fault_id)
                if fault is not None and fault.status == FaultStatus.RESOLVED:
                    alert_service.handle_fault_resolved(fault)
                return

            if action.status == RecoveryStatus.FAILED:
                retries_exhausted = action.attempt_number >= action.max_retries
                alert_service.handle_recovery_failure(action, retries_exhausted=retries_exhausted)
        except Exception as exc:
            logger.warning("Recovery alert integration skipped action_id=%s reason=%s", action.id, str(exc))
