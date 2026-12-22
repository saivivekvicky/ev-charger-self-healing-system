"""Training pipeline for telemetry anomaly model."""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai_engine.feature_engineering import FeatureEngineer
from app.models import Charger, Telemetry


class TrainingPipelineError(Exception):
    """Raised when training dataset preparation fails."""


class TrainingPipeline:
    """Prepare feature matrix and synthetic labelled evaluation set."""

    def __init__(self) -> None:
        self.feature_engineer = FeatureEngineer()

    def build_training_matrix(self, db: Session, *, min_rows: int = 50) -> tuple[np.ndarray, list[str], int]:
        rows = list(db.scalars(select(Telemetry).order_by(Telemetry.timestamp.asc())).all())
        if len(rows) < min_rows:
            raise TrainingPipelineError(f"Insufficient telemetry data for training (need >= {min_rows}, got {len(rows)})")

        chargers = {charger.id: charger for charger in db.scalars(select(Charger)).all()}
        grouped: dict[int, list[Telemetry]] = {}
        for row in rows:
            grouped.setdefault(row.charger_id, []).append(row)

        feature_rows: list[list[float]] = []
        for charger_id, telemetry_rows in grouped.items():
            charger = chargers.get(charger_id)
            if charger is None:
                continue
            for index, row in enumerate(telemetry_rows):
                history = telemetry_rows[max(0, index - 20) : index + 1]
                features = self.feature_engineer.extract(charger=charger, telemetry=row, history=history, now=self._to_utc(row.timestamp))
                feature_rows.append([features[key] for key in FeatureEngineer.SUPPORTED_FEATURES])

        matrix = np.asarray(feature_rows, dtype=float)
        if matrix.shape[0] < min_rows:
            raise TrainingPipelineError(f"Insufficient feature rows for training (need >= {min_rows}, got {matrix.shape[0]})")

        return matrix, FeatureEngineer.SUPPORTED_FEATURES, matrix.shape[0]

    def build_synthetic_evaluation_dataset(self) -> tuple[np.ndarray, list[int]]:
        rng = np.random.default_rng(42)
        normal = rng.normal(loc=0.0, scale=0.4, size=(120, len(FeatureEngineer.SUPPORTED_FEATURES)))
        abnormal = rng.normal(loc=2.5, scale=0.9, size=(40, len(FeatureEngineer.SUPPORTED_FEATURES)))
        features = np.vstack([normal, abnormal])
        labels = [0] * len(normal) + [1] * len(abnormal)
        return features, labels

    def build_synthetic_fault_dataset(self) -> pd.DataFrame:
        # demo-only synthetic labelled scenarios for classifier validation
        return pd.DataFrame(
            [
                {"fault_type": "OVERHEATING", "temperature": 90.0, "voltage": 410.0, "current": 80.0, "frequency": 50.0, "power_kw": 40.0},
                {"fault_type": "LOW_VOLTAGE", "temperature": 38.0, "voltage": 300.0, "current": 90.0, "frequency": 50.0, "power_kw": 28.0},
                {"fault_type": "HIGH_VOLTAGE", "temperature": 37.0, "voltage": 500.0, "current": 70.0, "frequency": 50.0, "power_kw": 50.0},
                {"fault_type": "OVERCURRENT", "temperature": 42.0, "voltage": 410.0, "current": 190.0, "frequency": 50.0, "power_kw": 75.0},
                {"fault_type": "ABNORMAL_FREQUENCY", "temperature": 35.0, "voltage": 410.0, "current": 85.0, "frequency": 48.5, "power_kw": 38.0},
            ]
        )

    def _to_utc(self, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
