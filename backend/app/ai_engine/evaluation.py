"""Evaluation helpers for anomaly and fault diagnosis components."""

from __future__ import annotations

from datetime import datetime, timezone

from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score


def evaluate_binary_anomaly(y_true: list[int], y_pred: list[int]) -> dict[str, object]:
    if not y_true or len(y_true) != len(y_pred):
        return {
            "available": False,
            "reason": "Invalid or empty evaluation labels",
        }

    precision = precision_score(y_true, y_pred, zero_division=0)
    recall = recall_score(y_true, y_pred, zero_division=0)
    f1 = f1_score(y_true, y_pred, zero_division=0)
    matrix = confusion_matrix(y_true, y_pred).tolist()

    return {
        "available": True,
        "precision": round(float(precision), 4),
        "recall": round(float(recall), 4),
        "f1_score": round(float(f1), 4),
        "confusion_matrix": matrix,
        "evaluation_timestamp": datetime.now(tz=timezone.utc).isoformat(),
        "dataset_size": len(y_true),
        "limitations": "Metrics are based on synthetic labelled scenarios for demonstration, not production-grade field validation.",
    }
