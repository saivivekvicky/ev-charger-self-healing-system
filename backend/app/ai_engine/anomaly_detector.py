"""IsolationForest-based anomaly detector utilities."""

from __future__ import annotations

import pickle
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from sklearn.ensemble import IsolationForest


@dataclass
class AnomalyInferenceResult:
    anomaly_detected: bool
    anomaly_score: float


class IsolationForestDetector:
    """Wrap IsolationForest with persistence and deterministic settings."""

    def __init__(
        self,
        *,
        contamination: float = 0.08,
        n_estimators: int = 120,
        random_state: int = 42,
    ) -> None:
        self.contamination = contamination
        self.n_estimators = n_estimators
        self.random_state = random_state
        self.model = IsolationForest(
            contamination=contamination,
            n_estimators=n_estimators,
            random_state=random_state,
        )
        self._trained = False

    @property
    def is_trained(self) -> bool:
        return self._trained

    def train(self, feature_matrix: np.ndarray) -> None:
        if feature_matrix.shape[0] < 20:
            raise ValueError("Insufficient data for anomaly model training")
        self.model.fit(feature_matrix)
        self._trained = True

    def infer(self, feature_vector: np.ndarray) -> AnomalyInferenceResult:
        if not self._trained:
            return AnomalyInferenceResult(anomaly_detected=False, anomaly_score=0.0)

        prediction = self.model.predict(feature_vector.reshape(1, -1))[0]
        decision = self.model.decision_function(feature_vector.reshape(1, -1))[0]
        anomaly_score = float(max(0.0, min(1.0, 0.5 - decision)))
        return AnomalyInferenceResult(anomaly_detected=prediction == -1, anomaly_score=anomaly_score)

    def save(self, file_path: str | Path) -> None:
        path = Path(file_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as handle:
            pickle.dump(self.model, handle)

    def load(self, file_path: str | Path) -> bool:
        path = Path(file_path)
        if not path.exists():
            return False
        with path.open("rb") as handle:
            loaded: IsolationForest = pickle.load(handle)
        self.model = loaded
        self._trained = True
        return True
