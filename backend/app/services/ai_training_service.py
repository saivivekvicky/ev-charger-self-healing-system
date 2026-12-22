"""Background orchestration for AI model training jobs."""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy.orm import Session, sessionmaker

from app.db.database import SessionLocal
from app.services.ai_fault_detection_service import AIFaultDetectionService, AIDetectionServiceError, MODEL_MANAGER

logger = logging.getLogger(__name__)


class AITrainingService:
    """Coordinate managed asynchronous training execution."""

    def __init__(self, session_factory: sessionmaker[Session] = SessionLocal) -> None:
        self._session_factory = session_factory
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None

    def configure(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    async def start_training(self) -> dict[str, object]:
        async with self._lock:
            if self._task and not self._task.done():
                return {
                    "started": False,
                    "training_status": MODEL_MANAGER.training_status,
                    "detail": "Training already in progress",
                }

            MODEL_MANAGER.training_status = "queued"
            self._task = asyncio.create_task(self._run_training(), name="ai-model-training")

        return {
            "started": True,
            "training_status": MODEL_MANAGER.training_status,
            "detail": "Training job started",
        }

    async def _run_training(self) -> None:
        db = self._session_factory()
        MODEL_MANAGER.training_status = "running"
        try:
            service = AIFaultDetectionService(db)
            await asyncio.to_thread(service.train_model)
            logger.info("AI model training completed model_version=%s", MODEL_MANAGER.model_version)
        except Exception as exc:
            db.rollback()
            MODEL_MANAGER.mark_training_failed()
            logger.exception("AI model training failed: %s", str(exc))
        finally:
            db.close()


ai_training_service = AITrainingService()


def get_ai_training_service() -> AITrainingService:
    return ai_training_service
