"""Telemetry feature engineering for anomaly and fault analysis."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.models import Charger, Telemetry


class FeatureEngineer:
    """Build deterministic features from charger telemetry and history."""

    SUPPORTED_FEATURES = [
        "voltage_deviation",
        "current_deviation",
        "temperature_deviation",
        "power_deviation",
        "voltage_stability",
        "current_stability",
        "temperature_trend",
        "power_fluctuation_pct",
        "rolling_mean_power",
        "rolling_std_power",
        "temperature_rate_increase",
        "telemetry_availability",
        "heartbeat_freshness",
    ]

    def __init__(self, *, nominal_temp_c: float = 35.0) -> None:
        self.nominal_temp_c = nominal_temp_c

    def extract(
        self,
        *,
        charger: Charger,
        telemetry: Telemetry | None,
        history: list[Telemetry],
        now: datetime | None = None,
    ) -> dict[str, float]:
        now_utc = self._to_utc(now or datetime.now(tz=timezone.utc))
        if telemetry is None:
            return {key: 0.0 for key in self.SUPPORTED_FEATURES}

        ordered_history = sorted(history, key=lambda row: self._to_utc(row.timestamp))
        recent = ordered_history[-20:] if len(ordered_history) > 20 else ordered_history

        nominal_voltage = self._nominal_voltage_for_charger(charger)
        expected_current = self._expected_current(charger, nominal_voltage)
        expected_power = max(charger.maximum_power_kw, 1.0)

        voltage_values = [max(row.voltage, 0.0) for row in recent] or [telemetry.voltage]
        current_values = [max(row.current, 0.0) for row in recent] or [telemetry.current]
        power_values = [max(row.power_kw, 0.0) for row in recent] or [telemetry.power_kw]
        temp_values = [row.temperature for row in recent] or [telemetry.temperature]

        telemetry_ts = self._to_utc(telemetry.timestamp)
        heartbeat_age_sec = max((now_utc - telemetry_ts).total_seconds(), 0.0)

        rolling_mean_power = sum(power_values) / max(len(power_values), 1)
        rolling_std_power = self._std(power_values)

        temperature_trend = 0.0
        temperature_rate_increase = 0.0
        if len(recent) >= 2:
            previous = recent[-2]
            current = recent[-1]
            prev_temp = previous.temperature
            curr_temp = current.temperature
            temperature_trend = curr_temp - prev_temp

            delta_seconds = max((self._to_utc(current.timestamp) - self._to_utc(previous.timestamp)).total_seconds(), 1.0)
            temperature_rate_increase = (curr_temp - prev_temp) / delta_seconds

        baseline_power = rolling_mean_power if rolling_mean_power > 0 else expected_power
        power_fluctuation_pct = abs(telemetry.power_kw - baseline_power) / max(baseline_power, 1.0)

        features = {
            "voltage_deviation": (telemetry.voltage - nominal_voltage) / max(nominal_voltage, 1.0),
            "current_deviation": (telemetry.current - expected_current) / max(expected_current, 1.0),
            "temperature_deviation": telemetry.temperature - self.nominal_temp_c,
            "power_deviation": (telemetry.power_kw - expected_power) / max(expected_power, 1.0),
            "voltage_stability": self._std(voltage_values),
            "current_stability": self._std(current_values),
            "temperature_trend": temperature_trend,
            "power_fluctuation_pct": power_fluctuation_pct,
            "rolling_mean_power": rolling_mean_power,
            "rolling_std_power": rolling_std_power,
            "temperature_rate_increase": temperature_rate_increase,
            "telemetry_availability": 1.0,
            "heartbeat_freshness": 1 / (1 + heartbeat_age_sec),
        }

        return {key: float(features.get(key, 0.0)) for key in self.SUPPORTED_FEATURES}

    def _expected_current(self, charger: Charger, voltage: float) -> float:
        power_w = max(charger.maximum_power_kw, 1.0) * 1000
        if "AC" in charger.charger_type.upper():
            return power_w / (1.732 * voltage)
        return power_w / voltage

    def _nominal_voltage_for_charger(self, charger: Charger) -> float:
        if "AC" in charger.charger_type.upper():
            return 415.0
        if "DC" in charger.charger_type.upper():
            return 750.0
        return 400.0

    def _to_utc(self, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def _std(self, values: list[float]) -> float:
        if len(values) <= 1:
            return 0.0
        mean = sum(values) / len(values)
        variance = sum((value - mean) ** 2 for value in values) / len(values)
        return variance**0.5
