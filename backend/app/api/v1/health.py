"""Health endpoints for service and database readiness."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, status

from app.db.database import verify_database_connectivity

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("", summary="Service health check")
def health_check() -> dict[str, str]:
    """Return a simple service health signal."""
    return {
        "status": "ok",
        "service": "api",
        "timestamp": datetime.now(tz=timezone.utc).isoformat(),
    }


@router.get("/database", summary="Database health check", status_code=status.HTTP_200_OK)
def database_health_check() -> dict[str, str]:
    """Return database connection status without exposing credentials."""
    return verify_database_connectivity()
