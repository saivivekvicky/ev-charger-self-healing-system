"""Fault diagnosis recommendations and explanations."""

from __future__ import annotations

from app.ai_engine.fault_classifier import FaultIndicator


_DIAGNOSIS_MAP: dict[str, dict[str, list[str]]] = {
    "OVERHEATING": {
        "possible_root_causes": [
            "Cooling system malfunction.",
            "Excessive operating load.",
            "Ambient temperature influence.",
            "Ventilation obstruction.",
        ],
        "recommended_actions": [
            "Inspect cooling system.",
            "Check ventilation and airflow.",
            "Reduce charger load if required.",
            "Escalate to maintenance when necessary.",
        ],
    },
    "LOW_VOLTAGE": {
        "possible_root_causes": [
            "Input supply sag.",
            "Cable or connector resistance increase.",
            "Upstream grid instability.",
        ],
        "recommended_actions": [
            "Inspect incoming supply quality.",
            "Check terminal and connector integrity.",
            "Review site electrical load profile.",
        ],
    },
    "HIGH_VOLTAGE": {
        "possible_root_causes": [
            "Regulation drift in power electronics.",
            "Supply overvoltage event.",
        ],
        "recommended_actions": [
            "Inspect regulation controls.",
            "Verify input voltage levels.",
            "Escalate if repeated overvoltage occurs.",
        ],
    },
    "OVERCURRENT": {
        "possible_root_causes": [
            "Unexpected load demand.",
            "Current control loop instability.",
            "Power stage stress condition.",
        ],
        "recommended_actions": [
            "Inspect current control loops.",
            "Validate load profile and connectors.",
            "Perform controlled power-stage diagnostics.",
        ],
    },
    "POWER_FLUCTUATION": {
        "possible_root_causes": [
            "Intermittent load behavior.",
            "Control instability.",
            "Supply side disturbance.",
        ],
        "recommended_actions": [
            "Inspect control stability logs.",
            "Check grid/input variability.",
            "Monitor repeated fluctuation windows.",
        ],
    },
    "COMMUNICATION_FAILURE": {
        "possible_root_causes": [
            "Telemetry communication interruption.",
            "Network outage.",
            "Device heartbeat publishing failure.",
        ],
        "recommended_actions": [
            "Verify device connectivity.",
            "Inspect network gateway and link quality.",
            "Restart telemetry services if required.",
        ],
    },
    "ABNORMAL_FREQUENCY": {
        "possible_root_causes": [
            "Input AC frequency instability.",
            "Measurement chain issue.",
        ],
        "recommended_actions": [
            "Validate frequency sensing accuracy.",
            "Inspect upstream AC source stability.",
        ],
    },
    "UNKNOWN_ANOMALY": {
        "possible_root_causes": [
            "Unclassified abnormal pattern.",
            "Emerging operating condition not covered by rules.",
        ],
        "recommended_actions": [
            "Review recent telemetry trends.",
            "Collect additional observations.",
            "Escalate for expert diagnostics.",
        ],
    },
}


def build_diagnosis(indicator: FaultIndicator) -> dict[str, object]:
    profile = _DIAGNOSIS_MAP.get(indicator.fault_type, _DIAGNOSIS_MAP["UNKNOWN_ANOMALY"])
    return {
        "fault_type": indicator.fault_type,
        "description": indicator.reason,
        "affected_parameters": [indicator.affected_parameter],
        "detected_values": {indicator.affected_parameter: indicator.observed},
        "expected_values": {indicator.affected_parameter: indicator.expected},
        "possible_root_causes": profile["possible_root_causes"],
        "recommended_actions": profile["recommended_actions"],
    }
