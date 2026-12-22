"""Rule-based hybrid fault classification."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from app.core.config import get_settings
from app.models import Charger

settings = get_settings()


@dataclass
class FaultIndicator:
    fault_type: str
    affected_parameter: str
    observed: float
    expected: float
    magnitude: float
    reason: str


class RuleBasedFaultClassifier:
    """Explainable rule-based fault detection using telemetry features."""

    def classify(
        self,
        *,
        charger: Charger,
        features: dict[str, float],
        telemetry_values: dict[str, float],
        heartbeat_age_seconds: float,
        anomaly_detected: bool,
    ) -> list[FaultIndicator]:
        indicators: list[FaultIndicator] = []

        temperature = telemetry_values["temperature"]
        if temperature >= settings.HEALTH_TEMP_WARNING_C:
            indicators.append(
                FaultIndicator(
                    fault_type="OVERHEATING",
                    affected_parameter="temperature",
                    observed=temperature,
                    expected=settings.HEALTH_TEMP_WARNING_C,
                    magnitude=max(0.0, temperature - settings.HEALTH_TEMP_WARNING_C),
                    reason="Temperature exceeded warning threshold",
                )
            )

        voltage_dev = features["voltage_deviation"]
        if voltage_dev <= -settings.HEALTH_VOLTAGE_WARNING_DEVIATION:
            indicators.append(
                FaultIndicator(
                    fault_type="LOW_VOLTAGE",
                    affected_parameter="voltage",
                    observed=telemetry_values["voltage"],
                    expected=telemetry_values["voltage"] / max(1 + voltage_dev, 0.001),
                    magnitude=abs(voltage_dev),
                    reason="Voltage below expected nominal range",
                )
            )
        elif voltage_dev >= settings.HEALTH_VOLTAGE_WARNING_DEVIATION:
            indicators.append(
                FaultIndicator(
                    fault_type="HIGH_VOLTAGE",
                    affected_parameter="voltage",
                    observed=telemetry_values["voltage"],
                    expected=telemetry_values["voltage"] / max(1 + voltage_dev, 0.001),
                    magnitude=abs(voltage_dev),
                    reason="Voltage above expected nominal range",
                )
            )

        current_dev = features["current_deviation"]
        if current_dev >= 0.2:
            indicators.append(
                FaultIndicator(
                    fault_type="OVERCURRENT",
                    affected_parameter="current",
                    observed=telemetry_values["current"],
                    expected=telemetry_values["current"] / max(1 + current_dev, 0.001),
                    magnitude=current_dev,
                    reason="Current exceeded expected operating threshold",
                )
            )

        power_fluctuation = features["power_fluctuation_pct"]
        if power_fluctuation >= settings.HEALTH_POWER_WARNING_FLUCTUATION_PERCENT:
            indicators.append(
                FaultIndicator(
                    fault_type="POWER_FLUCTUATION",
                    affected_parameter="power_kw",
                    observed=telemetry_values["power_kw"],
                    expected=max(telemetry_values["power_kw"] / (1 + power_fluctuation), 0.1),
                    magnitude=power_fluctuation,
                    reason="Power fluctuation above configured threshold",
                )
            )

        frequency = telemetry_values["frequency"]
        if "AC" in charger.charger_type.upper() and abs(frequency - 50.0) >= 0.7:
            indicators.append(
                FaultIndicator(
                    fault_type="ABNORMAL_FREQUENCY",
                    affected_parameter="frequency",
                    observed=frequency,
                    expected=50.0,
                    magnitude=abs(frequency - 50.0),
                    reason="Frequency deviated from nominal AC frequency",
                )
            )

        if heartbeat_age_seconds > settings.HEALTH_HEARTBEAT_TIMEOUT_SECONDS:
            indicators.append(
                FaultIndicator(
                    fault_type="COMMUNICATION_FAILURE",
                    affected_parameter="heartbeat",
                    observed=heartbeat_age_seconds,
                    expected=float(settings.HEALTH_HEARTBEAT_TIMEOUT_SECONDS),
                    magnitude=heartbeat_age_seconds - settings.HEALTH_HEARTBEAT_TIMEOUT_SECONDS,
                    reason="Heartbeat timeout exceeded",
                )
            )

        if anomaly_detected and not indicators:
            indicators.append(
                FaultIndicator(
                    fault_type="UNKNOWN_ANOMALY",
                    affected_parameter="anomaly",
                    observed=1.0,
                    expected=0.0,
                    magnitude=1.0,
                    reason="Model detected anomaly without deterministic rule match",
                )
            )

        return indicators
