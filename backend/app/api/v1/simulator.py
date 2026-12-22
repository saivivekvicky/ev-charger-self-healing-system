"""Simulation control and fault injection APIs."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.simulator import (
    ClearFaultRequest,
    InjectFaultRequest,
    InjectedFaultResponse,
    SimulationStartRequest,
    SimulationStatusResponse,
)
from app.services.fault_injection_service import FaultInjectionService, FaultInjectionServiceError
from app.services.telemetry_simulator import (
    get_fault_injection_service,
    get_telemetry_simulator,
    TelemetrySimulatorAlreadyRunningError,
    TelemetrySimulatorEngine,
    TelemetrySimulatorError,
    TelemetrySimulatorNotRunningError,
)

router = APIRouter(prefix="/simulator", tags=["Simulator"])


def get_simulator() -> TelemetrySimulatorEngine:
    return get_telemetry_simulator()


def get_fault_service() -> FaultInjectionService:
    return get_fault_injection_service()


@router.post(
    "/start",
    response_model=SimulationStatusResponse,
    summary="Start simulation",
    description="Start managed background telemetry simulation with configurable interval and optional charger scope.",
)
async def start_simulation(
    payload: SimulationStartRequest,
    simulator: Annotated[TelemetrySimulatorEngine, Depends(get_simulator)],
) -> SimulationStatusResponse:
    try:
        status_payload = await simulator.start(interval_seconds=payload.interval_seconds, charger_ids=payload.charger_ids)
        return SimulationStatusResponse(**status_payload)
    except TelemetrySimulatorAlreadyRunningError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except TelemetrySimulatorError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/stop",
    response_model=SimulationStatusResponse,
    summary="Stop simulation",
    description="Stop simulation loop gracefully and release managed task resources.",
)
async def stop_simulation(
    simulator: Annotated[TelemetrySimulatorEngine, Depends(get_simulator)],
) -> SimulationStatusResponse:
    try:
        status_payload = await simulator.stop()
        return SimulationStatusResponse(**status_payload)
    except TelemetrySimulatorNotRunningError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/status",
    response_model=SimulationStatusResponse,
    summary="Simulation status",
    description="Return current simulator runtime status and counters.",
)
def get_simulation_status(
    simulator: Annotated[TelemetrySimulatorEngine, Depends(get_simulator)],
) -> SimulationStatusResponse:
    return SimulationStatusResponse(**simulator.status())


@router.post(
    "/inject-fault",
    response_model=InjectedFaultResponse,
    summary="Inject simulated fault",
    description="Inject a temporary simulation-only fault scenario for one charger.",
)
def inject_fault(
    payload: InjectFaultRequest,
    db: Annotated[Session, Depends(get_db)],
    fault_service: Annotated[FaultInjectionService, Depends(get_fault_service)],
) -> InjectedFaultResponse:
    try:
        return fault_service.inject_fault(db, payload)
    except FaultInjectionServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/clear-fault",
    summary="Clear simulated fault",
    description="Remove active simulated fault for a charger.",
)
def clear_fault(
    payload: ClearFaultRequest,
    fault_service: Annotated[FaultInjectionService, Depends(get_fault_service)],
) -> dict[str, bool]:
    return {"cleared": fault_service.clear_fault(payload.charger_id)}


@router.get(
    "/injected-faults",
    response_model=list[InjectedFaultResponse],
    summary="List active simulated faults",
    description="Return currently active simulation-only fault scenarios.",
)
def get_injected_faults(
    fault_service: Annotated[FaultInjectionService, Depends(get_fault_service)],
) -> list[InjectedFaultResponse]:
    return fault_service.get_active_faults()
