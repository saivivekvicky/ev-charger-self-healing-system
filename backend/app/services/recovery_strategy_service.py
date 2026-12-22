"""Recovery strategy selection for simulated charger self-healing."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RecoveryStrategy:
    fault_type: str
    action_type: str
    description: str
    timeout_seconds: int


class RecoveryStrategyNotFoundError(Exception):
    """Raised when no strategy exists for a fault type."""


class RecoveryStrategyService:
    """Select deterministic simulated strategies for supported fault types."""

    def select(self, *, fault_type: str, severity: str, timeout_seconds: int) -> RecoveryStrategy:
        normalized = fault_type.upper().strip()

        strategy_map = {
            "OVERHEATING": RecoveryStrategy(
                fault_type="OVERHEATING",
                action_type="COOLING_AND_LOAD_REDUCTION",
                description=f"Simulate cooling cycle and temporary load reduction for severity {severity}.",
                timeout_seconds=timeout_seconds,
            ),
            "LOW_VOLTAGE": RecoveryStrategy(
                fault_type="LOW_VOLTAGE",
                action_type="POWER_SUPPLY_STABILIZATION",
                description=f"Simulate power supply stabilization and voltage normalization for severity {severity}.",
                timeout_seconds=timeout_seconds,
            ),
            "OVERCURRENT": RecoveryStrategy(
                fault_type="OVERCURRENT",
                action_type="CURRENT_LIMIT_AND_CONTROLLED_RESTART",
                description=f"Simulate current limiting followed by controlled restart for severity {severity}.",
                timeout_seconds=timeout_seconds,
            ),
            "COMMUNICATION_FAILURE": RecoveryStrategy(
                fault_type="COMMUNICATION_FAILURE",
                action_type="COMMUNICATION_RESET_AND_RECONNECT",
                description=f"Simulate communication stack reset and reconnection attempt for severity {severity}.",
                timeout_seconds=timeout_seconds,
            ),
            "POWER_FLUCTUATION": RecoveryStrategy(
                fault_type="POWER_FLUCTUATION",
                action_type="POWER_STABILIZATION_AND_SYSTEM_RESTART",
                description=f"Simulate power stabilization and system restart for severity {severity}.",
                timeout_seconds=timeout_seconds,
            ),
        }

        strategy = strategy_map.get(normalized)
        if strategy is None:
            raise RecoveryStrategyNotFoundError(f"No recovery strategy defined for fault type '{fault_type}'")
        return strategy

    def supported_fault_types(self) -> set[str]:
        return {
            "OVERHEATING",
            "LOW_VOLTAGE",
            "OVERCURRENT",
            "COMMUNICATION_FAILURE",
            "POWER_FLUCTUATION",
        }
