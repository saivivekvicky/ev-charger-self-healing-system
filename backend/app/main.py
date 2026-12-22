"""FastAPI application entry point."""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.ai import router as ai_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.alerts import router as alerts_router
from app.api.v1.chargers import router as charger_router
from app.api.v1.health import router as health_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.recovery import router as recovery_router
from app.api.v1.simulator import router as simulator_router
from app.api.v1.telemetry import router as telemetry_router
from app.core.config import configure_logging, get_settings
from app.core.security import generate_request_id
from app.db.database import verify_database_connectivity
from app.services.realtime_event_service import get_realtime_event_service
from app.services.telemetry_simulator import get_telemetry_simulator

settings = get_settings()
configure_logging(settings.LOG_LEVEL)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Handle application startup and shutdown events."""
    get_realtime_event_service().set_event_loop(asyncio.get_running_loop())
    logger.info("Starting %s in %s mode", settings.APP_NAME, settings.ENVIRONMENT)
    db_status = verify_database_connectivity()
    logger.info(
        "Database startup check: database_status=%s connection_status=%s",
        db_status["database_status"],
        db_status["connection_status"],
    )
    yield
    await get_telemetry_simulator().shutdown()
    logger.info("Shutting down %s", settings.APP_NAME)


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Backend API for AI-Based EV Charger Self-Healing System.",
    debug=settings.DEBUG,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next: Any) -> JSONResponse:
    """Add request tracing and request/response logging."""
    request_id = generate_request_id()
    start_time = time.perf_counter()

    try:
        response = await call_next(request)
    except Exception:
        logger.exception("Unhandled exception for %s %s [rid=%s]", request.method, request.url.path, request_id)
        raise

    duration_ms = (time.perf_counter() - start_time) * 1000
    response.headers["X-Request-ID"] = request_id

    logger.info(
        "%s %s -> %s (%.2f ms) [rid=%s]",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
        request_id,
    )

    return response


@app.exception_handler(HTTPException)
async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
    """Handle known HTTP errors with uniform output and logging."""
    logger.warning("HTTP error: %s", exc.detail)
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    """Handle request validation failures in a consistent shape."""
    logger.warning("Validation error: %s", exc.errors())
    return JSONResponse(
        status_code=422,
        content={"detail": exc.errors()},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    """Handle unexpected server errors without leaking internals."""
    logger.exception("Unhandled server exception: %s", str(exc))
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal Server Error"},
    )


api_v1_router = APIRouter(prefix=settings.API_V1_PREFIX)
api_v1_router.include_router(health_router)
api_v1_router.include_router(charger_router)
api_v1_router.include_router(telemetry_router)
api_v1_router.include_router(simulator_router)
api_v1_router.include_router(ai_router)
api_v1_router.include_router(recovery_router)
api_v1_router.include_router(analytics_router)
api_v1_router.include_router(alerts_router)
api_v1_router.include_router(notifications_router)


app.include_router(api_v1_router)
