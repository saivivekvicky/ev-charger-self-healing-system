"""REST endpoints for EV charger management."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas.charger import (
    ChargerCreate,
    ChargerListResponse,
    ChargerResponse,
    ChargerStatisticsResponse,
    ChargerUpdate,
)
from app.services.charger_service import (
    ChargerAlreadyExistsError,
    ChargerDeleteConflictError,
    ChargerNotFoundError,
    ChargerService,
    ChargerServiceError,
    ChargerValidationError,
)

router = APIRouter(prefix="/chargers", tags=["Chargers"])


def get_charger_service(db: Annotated[Session, Depends(get_db)]) -> ChargerService:
    return ChargerService(db)


@router.post(
    "",
    response_model=ChargerResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register charger",
    description="Register a new EV charger in the platform.",
    responses={
        201: {"description": "Charger created successfully."},
        400: {"description": "Invalid business input or duplicate charger code."},
        500: {"description": "Internal database error."},
    },
)
def register_charger(
    payload: ChargerCreate,
    service: Annotated[ChargerService, Depends(get_charger_service)],
) -> ChargerResponse:
    try:
        charger = service.create_charger(payload)
        return ChargerResponse.model_validate(charger)
    except ChargerAlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ChargerServiceError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


@router.get(
    "",
    response_model=ChargerListResponse,
    summary="Get all chargers",
    description="Retrieve chargers with optional filtering, search, sorting, and pagination.",
    responses={
        200: {"description": "Paginated charger list."},
        400: {"description": "Invalid query parameter values."},
    },
)
def get_all_chargers(
    service: Annotated[ChargerService, Depends(get_charger_service)],
    page: Annotated[int, Query(ge=1, description="Page number", examples=[1])] = 1,
    page_size: Annotated[int, Query(ge=1, le=100, description="Number of records per page", examples=[10])] = 10,
    status_filter: Annotated[str | None, Query(alias="status", description="Filter by charger status")] = None,
    location: Annotated[str | None, Query(description="Filter by location (contains)")] = None,
    charger_type: Annotated[str | None, Query(description="Filter by charger type (contains)")] = None,
    search: Annotated[str | None, Query(description="Search by charger code or charger name")] = None,
    sort_by: Annotated[str, Query(description="Sort column", examples=["created_at", "charger_code"])] = "created_at",
    sort_order: Annotated[str, Query(pattern="^(asc|desc)$", description="Sort order", examples=["desc"])] = "desc",
) -> ChargerListResponse:
    try:
        result = service.get_all_chargers(
            page=page,
            page_size=page_size,
            status=status_filter,
            location=location,
            charger_type=charger_type,
            search=search,
            sort_by=sort_by,
            sort_order=sort_order,
        )
        return ChargerListResponse(
            items=[ChargerResponse.model_validate(item) for item in result["items"]],
            total=result["total"],
            page=result["page"],
            page_size=result["page_size"],
            total_pages=result["total_pages"],
        )
    except ChargerValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get(
    "/statistics",
    response_model=ChargerStatisticsResponse,
    summary="Get charger statistics",
    description="Return fleet-level charger status and health score statistics from the database.",
)
def get_charger_statistics(
    service: Annotated[ChargerService, Depends(get_charger_service)],
) -> ChargerStatisticsResponse:
    result = service.get_charger_statistics()
    return ChargerStatisticsResponse(**result)


@router.get(
    "/code/{charger_code}",
    response_model=ChargerResponse,
    summary="Get charger by code",
    description="Retrieve charger details by unique charger code.",
    responses={404: {"description": "Charger not found."}},
)
def get_charger_by_code(
    charger_code: str,
    service: Annotated[ChargerService, Depends(get_charger_service)],
) -> ChargerResponse:
    try:
        charger = service.get_charger_by_code(charger_code)
        return ChargerResponse.model_validate(charger)
    except ChargerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get(
    "/{charger_id}",
    response_model=ChargerResponse,
    summary="Get charger by id",
    description="Retrieve charger details by database id.",
    responses={404: {"description": "Charger not found."}},
)
def get_charger_by_id(
    charger_id: int,
    service: Annotated[ChargerService, Depends(get_charger_service)],
) -> ChargerResponse:
    try:
        charger = service.get_charger_by_id(charger_id)
        return ChargerResponse.model_validate(charger)
    except ChargerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.put(
    "/{charger_id}",
    response_model=ChargerResponse,
    summary="Update charger",
    description="Update charger profile fields. Monitoring-generated fields are not client updatable here.",
    responses={
        200: {"description": "Charger updated successfully."},
        404: {"description": "Charger not found."},
        500: {"description": "Internal database error."},
    },
)
def update_charger(
    charger_id: int,
    payload: ChargerUpdate,
    service: Annotated[ChargerService, Depends(get_charger_service)],
) -> ChargerResponse:
    try:
        charger = service.update_charger(charger_id, payload)
        return ChargerResponse.model_validate(charger)
    except ChargerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ChargerServiceError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


@router.delete(
    "/{charger_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete charger",
    description="Delete a charger only when no dependent historical records exist.",
    responses={
        204: {"description": "Charger deleted successfully."},
        404: {"description": "Charger not found."},
        409: {"description": "Dependent records exist; deletion blocked."},
    },
)
def delete_charger(
    charger_id: int,
    service: Annotated[ChargerService, Depends(get_charger_service)],
) -> Response:
    try:
        service.delete_charger(charger_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except ChargerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ChargerDeleteConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ChargerServiceError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc
