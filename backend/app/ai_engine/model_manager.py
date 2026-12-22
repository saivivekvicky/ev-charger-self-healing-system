"""Model lifecycle manager for anomaly detection engine."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from app.ai_engine.anomaly_detector import IsolationForestDetector


@dataclass
class ModelMetadata:
    model_loaded: bool
    model_name: str
    model_version: str
    training_status: str
    last_trained_at: str | None
    training_dataset_size: int
    supported_features: list[str]
    model_status: str


class AIModelManager:
    """Manage model loading, training metadata, and evaluation snapshots."""

    def __init__(self, *, model_path: str, supported_features: list[str]) -> None:
        self.model_path = Path(model_path)
        self.supported_features = supported_features
        self.detector = IsolationForestDetector(random_state=42)

        self.model_version = "untrained"
        self.training_status = "idle"
        self.last_trained_at: str | None = None
        self.training_dataset_size = 0
        self.model_status = "not_loaded"
        self.evaluation_metrics: dict[str, object] | None = None

        loaded = self.detector.load(self.model_path)
        if loaded:
            self.model_version = "loaded"
            self.model_status = "ready"

    def get_status(self) -> dict[str, object]:
        return ModelMetadata(
            model_loaded=self.detector.is_trained,
            model_name="IsolationForest",
            model_version=self.model_version,
            training_status=self.training_status,
            last_trained_at=self.last_trained_at,
            training_dataset_size=self.training_dataset_size,
            supported_features=self.supported_features,
            model_status=self.model_status,
        ).__dict__

    def train(self, feature_matrix: np.ndarray, *, model_version: str) -> None:
        self.training_status = "running"
        self.detector.train(feature_matrix)
        self.detector.save(self.model_path)
        self.model_version = model_version
        self.training_dataset_size = int(feature_matrix.shape[0])
        self.last_trained_at = datetime.now(tz=timezone.utc).isoformat()
        self.training_status = "completed"
        self.model_status = "ready"

    def mark_training_failed(self) -> None:
        self.training_status = "failed"
        self.model_status = "error"

    def infer(self, feature_vector: np.ndarray) -> dict[str, object]:
        result = self.detector.infer(feature_vector)
        return {
            "anomaly_detected": result.anomaly_detected,
            "anomaly_score": result.anomaly_score,
        }

    def set_evaluation_metrics(self, metrics: dict[str, object]) -> None:
        self.evaluation_metrics = metrics

    def get_evaluation_metrics(self) -> dict[str, object]:
        if self.evaluation_metrics is None:
            return {
                "available": False,
                "reason": "Model evaluation has not been executed yet",
            }
        return self.evaluation_metrics
