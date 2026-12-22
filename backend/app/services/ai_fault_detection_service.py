"""AI-based fault detection and diagnosis orchestration service."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from math import ceil
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.ai_engine.evaluation import evaluate_binary_anomaly
from app.ai_engine.fault_classifier import FaultIndicator, RuleBasedFaultClassifier
from app.ai_engine.fault_diagnosis import build_diagnosis
from app.ai_engine.feature_engineering import FeatureEngineer
from app.ai_engine.model_manager import AIModelManager
from app.ai_engine.training_pipeline import TrainingPipeline, TrainingPipelineError
from app.core.config import get_settings
from app.models import Charger, Fault, FaultSeverity, FaultStatus, Telemetry
from app.services.recovery_execution_service import (
    RecoveryConflictError,
    RecoveryExecutionService,
    RecoveryRetryLimitError,
    RecoveryServiceError,
    RecoveryUnsupportedFaultError,
)

logger = logging.getLogger(__name__)
settings = get_settings()


class AIDetectionServiceError(Exception):
    """Base AI detection service error."""


MODEL_MANAGER = AIModelManager(
    model_path=str(Path(__file__).resolve().parents[2] / "models" / "isolation_forest.pkl"),
    supported_features=FeatureEngineer.SUPPORTED_FEATURES,
)


class AIFaultDetectionService:
    """Run hybrid fault detection and persist/update incidents."""

    def __init__(self, db: Session):
        self.db = db
        self.feature_engineer = FeatureEngineer()
        self.classifier = RuleBasedFaultClassifier()

    def analyze_charger(self, charger_id: int, *, persist_faults: bool = True) -> dict[str, Any]:
        charger = self.db.get(Charger, charger_id)
        if charger is None:
            raise AIDetectionServiceError(f"Charger with id '{charger_id}' not found")

        history = list(
            self.db.scalars(
                select(Telemetry).where(Telemetry.charger_id == charger_id).order_by(Telemetry.timestamp.desc()).limit(30)
            ).all()
        )
        if not history:
            return {
                "charger_id": charger_id,
                "anomaly_detected": False,
                "detected_faults": [],
                "severity": None,
                "confidence_score": 0.0,
                "diagnostic_summary": "No telemetry available for analysis.",
                "recommended_actions": ["Collect telemetry before running fault analysis."],
                "analysis_timestamp": datetime.now(tz=timezone.utc),
            }

        latest = history[0]
        ordered_history = list(reversed(history))
        features = self.feature_engineer.extract(charger=charger, telemetry=latest, history=ordered_history, now=datetime.now(tz=timezone.utc))
        feature_vector = np.asarray([features[key] for key in FeatureEngineer.SUPPORTED_FEATURES], dtype=float)

        anomaly_result = MODEL_MANAGER.infer(feature_vector)

        heartbeat_age_seconds = max((datetime.now(tz=timezone.utc) - self._to_utc(latest.timestamp)).total_seconds(), 0.0)
        telemetry_values = {
            "voltage": latest.voltage,
            "current": latest.current,
            "power_kw": latest.power_kw,
            "temperature": latest.temperature,
            "frequency": latest.frequency,
        }

        indicators = self.classifier.classify(
            charger=charger,
            features=features,
            telemetry_values=telemetry_values,
            heartbeat_age_seconds=heartbeat_age_seconds,
            anomaly_detected=bool(anomaly_result["anomaly_detected"]),
        )

        detected_faults, max_severity, overall_confidence, recommendations = self._build_fault_payload(
            charger=charger,
            indicators=indicators,
            anomaly_score=float(anomaly_result["anomaly_score"]),
            feature_quality=self._feature_quality(features, history_count=len(history)),
        )

        if persist_faults:
            fault_ids_by_type = self._apply_fault_persistence(charger_id=charger_id, detected_faults=detected_faults)
            for item in detected_faults:
                item["fault_id"] = fault_ids_by_type.get(item["fault_type"])

        return {
            "charger_id": charger_id,
            "anomaly_detected": bool(anomaly_result["anomaly_detected"]),
            "detected_faults": detected_faults,
            "severity": max_severity,
            "confidence_score": overall_confidence,
            "diagnostic_summary": self._build_summary(detected_faults),
            "recommended_actions": recommendations,
            "analysis_timestamp": datetime.now(tz=timezone.utc),
        }

    def get_faults(
        self,
        *,
        charger_id: int | None,
        fault_type: str | None,
        severity: str | None,
        status: str | None,
        start_time: datetime | None,
        end_time: datetime | None,
        page: int,
        page_size: int,
    ) -> dict[str, Any]:
        query = select(Fault)
        filters = []

        if charger_id is not None:
            filters.append(Fault.charger_id == charger_id)
        if fault_type:
            filters.append(Fault.fault_type == fault_type)
        if severity:
            filters.append(Fault.severity == FaultSeverity(severity))
        if status:
            filters.append(Fault.status == FaultStatus(status))
        if start_time:
            filters.append(Fault.detected_at >= self._to_utc(start_time))
        if end_time:
            filters.append(Fault.detected_at <= self._to_utc(end_time))

        if filters:
            query = query.where(and_(*filters))

        total = self.db.scalar(select(func.count()).select_from(query.subquery())) or 0
        items = list(
            self.db.scalars(query.order_by(Fault.detected_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
        )

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": ceil(total / page_size) if total else 0,
        }

    def get_fault_by_id(self, fault_id: int) -> Fault:
        fault = self.db.get(Fault, fault_id)
        if fault is None:
            raise AIDetectionServiceError(f"Fault with id '{fault_id}' not found")
        return fault

    def train_model(self) -> dict[str, object]:
        pipeline = TrainingPipeline()
        matrix, _, dataset_size = pipeline.build_training_matrix(self.db)
        model_version = f"iforest-{datetime.now(tz=timezone.utc).strftime('%Y%m%d%H%M%S')}"

        MODEL_MANAGER.train(matrix, model_version=model_version)

        eval_features, eval_labels = pipeline.build_synthetic_evaluation_dataset()
        predictions = [1 if MODEL_MANAGER.infer(eval_features[index])["anomaly_detected"] else 0 for index in range(len(eval_labels))]
        metrics = evaluate_binary_anomaly(eval_labels, predictions)
        MODEL_MANAGER.set_evaluation_metrics(metrics)

        return {
            "model_version": model_version,
            "dataset_size": dataset_size,
            "metrics": metrics,
        }

    def _apply_fault_persistence(self, *, charger_id: int, detected_faults: list[dict[str, Any]]) -> dict[str, int]:
        from app.services.alert_service import AlertService

        active_faults = list(
            self.db.scalars(
                select(Fault).where(
                    Fault.charger_id == charger_id,
                    Fault.status.in_([FaultStatus.OPEN, FaultStatus.INVESTIGATING, FaultStatus.ESCALATED]),
                )
            ).all()
        )

        detected_by_type = {item["fault_type"]: item for item in detected_faults}
        newly_created_faults: list[Fault] = []
        newly_resolved_faults: list[Fault] = []
        persisted_by_type: dict[str, Fault] = {}

        for fault_type, payload in detected_by_type.items():
            existing = next((fault for fault in active_faults if fault.fault_type == fault_type), None)
            if existing:
                persisted_by_type[fault_type] = existing
                existing.severity = FaultSeverity(payload["severity"])
                existing.description = payload["description"]
                existing.confidence_score = payload["confidence_score"]
                existing.affected_parameters = payload["affected_parameters"]
                existing.diagnostic_details = payload["diagnostic_details"]
                existing.detection_source = "AI_HYBRID"
                existing.model_version = MODEL_MANAGER.model_version
                existing.last_evaluated_at = datetime.now(tz=timezone.utc)
                existing.normal_readings_count = 0
            else:
                created = Fault(
                    charger_id=charger_id,
                    fault_code=f"{fault_type[:5]}-{int(datetime.now(tz=timezone.utc).timestamp())}",
                    fault_type=fault_type,
                    severity=FaultSeverity(payload["severity"]),
                    description=payload["description"],
                    status=FaultStatus.OPEN,
                )
                created.confidence_score = payload["confidence_score"]
                created.affected_parameters = payload["affected_parameters"]
                created.diagnostic_details = payload["diagnostic_details"]
                created.detection_source = "AI_HYBRID"
                created.model_version = MODEL_MANAGER.model_version
                created.last_evaluated_at = datetime.now(tz=timezone.utc)
                created.normal_readings_count = 0
                self.db.add(created)
                newly_created_faults.append(created)
                persisted_by_type[fault_type] = created

        for existing in active_faults:
            if existing.fault_type in detected_by_type:
                continue
            existing.normal_readings_count = int(existing.normal_readings_count or 0) + 1
            existing.last_evaluated_at = datetime.now(tz=timezone.utc)
            if int(existing.normal_readings_count or 0) >= settings.AI_FAULT_CLEARANCE_READINGS:
                existing.status = FaultStatus.RESOLVED
                existing.resolved_at = datetime.now(tz=timezone.utc)
                newly_resolved_faults.append(existing)

        self.db.flush()

        alert_service = AlertService(self.db)
        for fault in newly_created_faults:
            alert_service.handle_fault_detected(fault)
        for fault in newly_resolved_faults:
            alert_service.handle_fault_resolved(fault)

        if settings.RECOVERY_AUTO_TRIGGER_ENABLED and newly_created_faults:
            self._trigger_automatic_recovery(newly_created_faults)

        return {fault_type: fault.id for fault_type, fault in persisted_by_type.items() if fault.id is not None}

    def _trigger_automatic_recovery(self, faults: list[Fault]) -> None:
        recovery_service = RecoveryExecutionService(self.db)
        for fault in faults:
            if fault.status == FaultStatus.RESOLVED:
                continue
            try:
                with self.db.begin_nested():
                    recovery_service.execute_recovery_for_fault(fault.id, trigger_source="AUTO", auto_commit=False)
            except (RecoveryUnsupportedFaultError, RecoveryRetryLimitError, RecoveryConflictError) as exc:
                logger.info(
                    "Auto recovery skipped fault_id=%s charger_id=%s reason=%s",
                    fault.id,
                    fault.charger_id,
                    str(exc),
                )
            except RecoveryServiceError as exc:
                logger.warning(
                    "Auto recovery failed fault_id=%s charger_id=%s reason=%s",
                    fault.id,
                    fault.charger_id,
                    str(exc),
                )
            except Exception as exc:
                logger.warning(
                    "Auto recovery unexpected failure fault_id=%s charger_id=%s reason=%s",
                    fault.id,
                    fault.charger_id,
                    str(exc),
                )

    def _build_fault_payload(
        self,
        *,
        charger: Charger,
        indicators: list[FaultIndicator],
        anomaly_score: float,
        feature_quality: float,
    ) -> tuple[list[dict[str, Any]], str | None, float, list[str]]:
        if not indicators:
            return [], None, 0.0, []

        fault_payloads: list[dict[str, Any]] = []
        max_severity_rank = 0
        confidence_values: list[float] = []
        actions: list[str] = []

        for indicator in indicators:
            diagnosis = build_diagnosis(indicator)
            severity, severity_rank = self._classify_severity(indicator=indicator, charger=charger)
            confidence = self._confidence_score(
                indicator=indicator,
                anomaly_score=anomaly_score,
                feature_quality=feature_quality,
                severity_rank=severity_rank,
            )
            max_severity_rank = max(max_severity_rank, severity_rank)
            confidence_values.append(confidence)
            actions.extend(diagnosis["recommended_actions"])

            fault_payloads.append(
                {
                    "fault_id": None,
                    "fault_type": indicator.fault_type,
                    "severity": severity,
                    "confidence_score": confidence,
                    "description": diagnosis["description"],
                    "affected_parameters": diagnosis["affected_parameters"],
                    "recommended_actions": diagnosis["recommended_actions"],
                    "diagnostic_details": diagnosis,
                }
            )

        severity_label = {1: "LOW", 2: "MEDIUM", 3: "HIGH", 4: "CRITICAL"}[max_severity_rank]
        overall_confidence = round(sum(confidence_values) / max(len(confidence_values), 1), 2)
        deduped_actions = sorted(set(actions))
        return fault_payloads, severity_label, overall_confidence, deduped_actions

    def _classify_severity(self, *, indicator: FaultIndicator, charger: Charger) -> tuple[str, int]:
        magnitude = indicator.magnitude
        health_factor = (100 - charger.health_score) / 100

        score = magnitude + health_factor
        if indicator.fault_type == "OVERHEATING":
            if indicator.observed >= settings.HEALTH_TEMP_CRITICAL_C:
                score += 1.8
            else:
                score += 0.9
        if indicator.fault_type == "COMMUNICATION_FAILURE":
            score += min(indicator.magnitude / max(settings.HEALTH_HEARTBEAT_TIMEOUT_SECONDS, 1), 2.0)

        if score >= 2.5:
            return "CRITICAL", 4
        if score >= 1.5:
            return "HIGH", 3
        if score >= 0.8:
            return "MEDIUM", 2
        return "LOW", 1

    def _confidence_score(
        self,
        *,
        indicator: FaultIndicator,
        anomaly_score: float,
        feature_quality: float,
        severity_rank: int,
    ) -> float:
        rule_strength = min(indicator.magnitude, 2.0) / 2.0
        severity_weight = severity_rank / 4.0
        base = 55 + (rule_strength * 20) + (feature_quality * 15) + (severity_weight * 10)
        if indicator.fault_type == "UNKNOWN_ANOMALY":
            base = 40 + (anomaly_score * 30) + (feature_quality * 20)
        else:
            base += anomaly_score * 5
        return round(max(0.0, min(100.0, base)), 2)

    def _feature_quality(self, features: dict[str, float], *, history_count: int) -> float:
        availability = features.get("telemetry_availability", 0.0)
        freshness = features.get("heartbeat_freshness", 0.0)
        history_factor = min(history_count / 30.0, 1.0)
        return max(0.0, min(1.0, (availability * 0.4) + (freshness * 0.2) + (history_factor * 0.4)))

    def _build_summary(self, faults: list[dict[str, Any]]) -> str:
        if not faults:
            return "No fault indicators detected."
        fault_types = ", ".join(sorted({fault["fault_type"] for fault in faults}))
        return f"Detected potential faults: {fault_types}."

    def _to_utc(self, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
