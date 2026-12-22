"""Schemas for monitoring and analytics APIs."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class ChargerHealthRecordResponse(BaseModel):
    charger_id: int
    charger_code: str
    current_status: str
    health_status: str
    latest_voltage: float | None
    latest_current: float | None
    latest_power: float | None
    latest_temperature: float | None
    latest_frequency: float | None
    latest_energy_delivered: float | None
    active_fault_count: int
    last_telemetry_received_at: datetime | None
    last_recovery_at: datetime | None
    overall_health_score: float


class ChargerHealthListResponse(BaseModel):
    items: list[ChargerHealthRecordResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ChargerAvailabilityResponse(BaseModel):
    charger_id: int
    period_start: datetime
    period_end: datetime
    reliable: bool
    reliable_data_start: datetime | None
    total_monitoring_duration_seconds: float
    uptime_duration_seconds: float
    downtime_duration_seconds: float
    uptime_percentage: float
    downtime_percentage: float
    offline_events: int
    average_downtime_duration_seconds: float
    longest_downtime_duration_seconds: float


class AvailabilitySummaryResponse(BaseModel):
    period_start: datetime
    period_end: datetime
    charger_count: int
    reliable_charger_count: int
    total_monitoring_duration_seconds: float
    total_uptime_duration_seconds: float
    total_downtime_duration_seconds: float
    uptime_percentage: float
    downtime_percentage: float
    offline_events: int
    average_downtime_duration_seconds: float
    longest_downtime_duration_seconds: float


class MetricCountResponse(BaseModel):
    key: str
    count: int


class FaultSummaryResponse(BaseModel):
    total_faults: int
    active_faults: int
    resolved_faults: int
    most_frequent_fault_type: str | None
    average_fault_resolution_time_seconds: float
    fault_recurrence_count: int
    by_fault_type: list[MetricCountResponse]
    by_severity: list[MetricCountResponse]


class FaultTrendPointResponse(BaseModel):
    bucket: datetime
    count: int


class FaultTrendResponse(BaseModel):
    interval: str
    points: list[FaultTrendPointResponse]


class FaultByChargerRecordResponse(BaseModel):
    charger_id: int
    charger_code: str | None
    fault_count: int


class FaultByChargerResponse(BaseModel):
    items: list[FaultByChargerRecordResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class RecoveryFaultTypeRateResponse(BaseModel):
    fault_type: str
    total: int
    success: int
    failed: int
    success_rate: float


class RecoveryByChargerRecordResponse(BaseModel):
    charger_id: int
    charger_code: str | None
    total: int
    success: int
    failed: int
    pending: int
    success_rate: float


class RecoverySummaryResponse(BaseModel):
    total_recovery_attempts: int
    successful_recoveries: int
    failed_recoveries: int
    pending_recoveries: int
    recovery_success_percentage: float
    recovery_failure_percentage: float
    average_recovery_duration_seconds: float
    total_retries: int
    by_fault_type: list[RecoveryFaultTypeRateResponse]
    by_charger: list[RecoveryByChargerRecordResponse]


class RecoveryTrendPointResponse(BaseModel):
    bucket: datetime
    total: int
    success: int
    failed: int
    pending: int


class RecoveryTrendResponse(BaseModel):
    interval: str
    points: list[RecoveryTrendPointResponse]


class RecoveryByChargerResponse(BaseModel):
    items: list[RecoveryByChargerRecordResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class TelemetrySummaryResponse(BaseModel):
    charger_id: int
    period_start: datetime | None
    period_end: datetime | None
    average_voltage: float
    minimum_voltage: float
    maximum_voltage: float
    average_current: float
    maximum_current: float
    average_power: float
    maximum_power: float
    average_temperature: float
    maximum_temperature: float
    total_energy_delivered: float
    telemetry_record_count: int


class TelemetryTrendPointResponse(BaseModel):
    bucket: datetime
    average_voltage: float
    average_current: float
    average_temperature: float
    average_power: float
    record_count: int


class TelemetryTrendResponse(BaseModel):
    charger_id: int
    interval: str
    points: list[TelemetryTrendPointResponse]


class DashboardSummaryResponse(BaseModel):
    total_chargers: int
    online_chargers: int
    offline_chargers: int
    chargers_in_warning_state: int
    chargers_in_critical_state: int
    chargers_recovering: int
    total_active_faults: int
    total_faults: int
    total_recovery_attempts: int
    successful_recoveries: int
    failed_recoveries: int
    overall_recovery_success_rate: float
    average_charger_health_score: float
    total_energy_delivered: float
    system_uptime_percentage: float | None
    uptime_reliable: bool
