"""Business logic for EV charger management operations."""

from __future__ import annotations

from math import ceil
from typing import Any

from sqlalchemy import Select, case, func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import Charger, ChargerStatus, Fault, Prediction, RecoveryAction, Telemetry
from app.schemas.charger import ChargerCreate, ChargerUpdate


class ChargerServiceError(Exception):
    """Base service exception for charger management."""


class ChargerNotFoundError(ChargerServiceError):
    """Raised when a charger cannot be found."""


class ChargerAlreadyExistsError(ChargerServiceError):
    """Raised when a charger with duplicate code is requested."""


class ChargerDeleteConflictError(ChargerServiceError):
    """Raised when charger has dependent historical records."""


class ChargerValidationError(ChargerServiceError):
    """Raised when invalid request query/filter params are provided."""


class ChargerService:
    """Service layer for charger CRUD and analytics."""

    SORT_FIELDS = {
        "id": Charger.id,
        "charger_code": Charger.charger_code,
        "charger_name": Charger.charger_name,
        "location": Charger.location,
        "charger_type": Charger.charger_type,
        "status": Charger.status,
        "maximum_power_kw": Charger.maximum_power_kw,
        "health_score": Charger.health_score,
        "created_at": Charger.created_at,
        "updated_at": Charger.updated_at,
        "last_heartbeat": Charger.last_heartbeat,
    }

    def __init__(self, db: Session):
        self.db = db

    def create_charger(self, payload: ChargerCreate) -> Charger:
        existing = self.get_charger_by_code(payload.charger_code, raise_if_missing=False)
        if existing:
            raise ChargerAlreadyExistsError(f"Charger code '{payload.charger_code}' already exists")

        charger = Charger(**payload.model_dump())
        self.db.add(charger)

        try:
            self.db.commit()
            self.db.refresh(charger)
        except IntegrityError as exc:
            self.db.rollback()
            raise ChargerAlreadyExistsError(f"Charger code '{payload.charger_code}' already exists") from exc
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise ChargerServiceError("Failed to create charger") from exc

        return charger

    def get_charger_by_id(self, charger_id: int) -> Charger:
        charger = self.db.get(Charger, charger_id)
        if charger is None:
            raise ChargerNotFoundError(f"Charger with id '{charger_id}' not found")
        return charger

    def get_charger_by_code(self, charger_code: str, *, raise_if_missing: bool = True) -> Charger | None:
        query = select(Charger).where(Charger.charger_code == charger_code)
        charger = self.db.scalar(query)
        if charger is None and raise_if_missing:
            raise ChargerNotFoundError(f"Charger with code '{charger_code}' not found")
        return charger

    def get_all_chargers(
        self,
        *,
        page: int = 1,
        page_size: int = 10,
        status: str | None = None,
        location: str | None = None,
        charger_type: str | None = None,
        search: str | None = None,
        sort_by: str | None = "created_at",
        sort_order: str = "desc",
    ) -> dict[str, Any]:
        base_query = select(Charger)
        base_query = self._apply_filters(base_query, status=status, location=location, charger_type=charger_type, search=search)

        if sort_by and sort_by not in self.SORT_FIELDS:
            allowed = ", ".join(sorted(self.SORT_FIELDS.keys()))
            raise ChargerValidationError(f"Invalid sort_by '{sort_by}'. Allowed values: {allowed}")

        sort_column = self.SORT_FIELDS.get(sort_by or "created_at", Charger.created_at)
        if sort_order.lower() not in {"asc", "desc"}:
            raise ChargerValidationError("Invalid sort_order. Use 'asc' or 'desc'")

        ordered_query = base_query.order_by(sort_column.asc() if sort_order.lower() == "asc" else sort_column.desc())

        count_query = select(func.count()).select_from(base_query.subquery())
        total = self.db.scalar(count_query) or 0

        offset = (page - 1) * page_size
        items = list(self.db.scalars(ordered_query.offset(offset).limit(page_size)).all())
        total_pages = ceil(total / page_size) if total else 0

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }

    def update_charger(self, charger_id: int, payload: ChargerUpdate) -> Charger:
        charger = self.get_charger_by_id(charger_id)
        updates = payload.model_dump(exclude_unset=True)

        for key, value in updates.items():
            setattr(charger, key, value)

        try:
            self.db.commit()
            self.db.refresh(charger)
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise ChargerServiceError("Failed to update charger") from exc

        return charger

    def delete_charger(self, charger_id: int) -> None:
        charger = self.get_charger_by_id(charger_id)

        has_dependencies = any(
            [
                self._has_related_records(Telemetry, charger_id),
                self._has_related_records(Fault, charger_id),
                self._has_related_records(RecoveryAction, charger_id),
                self._has_related_records(Prediction, charger_id),
            ]
        )

        if has_dependencies:
            raise ChargerDeleteConflictError("Cannot delete charger with dependent historical records")

        try:
            self.db.delete(charger)
            self.db.commit()
        except SQLAlchemyError as exc:
            self.db.rollback()
            raise ChargerServiceError("Failed to delete charger") from exc

    def get_charger_statistics(self) -> dict[str, Any]:
        stats_query = select(
            func.count(Charger.id).label("total_chargers"),
            func.coalesce(func.sum(case((Charger.status == ChargerStatus.ONLINE, 1), else_=0)), 0).label("online_chargers"),
            func.coalesce(func.sum(case((Charger.status == ChargerStatus.OFFLINE, 1), else_=0)), 0).label("offline_chargers"),
            func.coalesce(func.sum(case((Charger.status == ChargerStatus.WARNING, 1), else_=0)), 0).label("warning_chargers"),
            func.coalesce(func.sum(case((Charger.status == ChargerStatus.FAULTY, 1), else_=0)), 0).label("faulty_chargers"),
            func.coalesce(func.sum(case((Charger.status == ChargerStatus.RECOVERING, 1), else_=0)), 0).label("recovering_chargers"),
            func.coalesce(func.avg(Charger.health_score), 0.0).label("average_health_score"),
        )

        result = self.db.execute(stats_query).mappings().one()
        return {
            "total_chargers": int(result["total_chargers"]),
            "online_chargers": int(result["online_chargers"]),
            "offline_chargers": int(result["offline_chargers"]),
            "warning_chargers": int(result["warning_chargers"]),
            "faulty_chargers": int(result["faulty_chargers"]),
            "recovering_chargers": int(result["recovering_chargers"]),
            "average_health_score": round(float(result["average_health_score"]), 2),
        }

    def _apply_filters(
        self,
        query: Select[tuple[Charger]],
        *,
        status: str | None,
        location: str | None,
        charger_type: str | None,
        search: str | None,
    ) -> Select[tuple[Charger]]:
        if status:
            try:
                status_value = ChargerStatus(status)
            except ValueError as exc:
                valid_values = ", ".join(item.value for item in ChargerStatus)
                raise ChargerValidationError(f"Invalid status '{status}'. Allowed: {valid_values}") from exc
            query = query.where(Charger.status == status_value)

        if location:
            query = query.where(Charger.location.ilike(f"%{location}%"))

        if charger_type:
            query = query.where(Charger.charger_type.ilike(f"%{charger_type}%"))

        if search:
            pattern = f"%{search}%"
            query = query.where(or_(Charger.charger_code.ilike(pattern), Charger.charger_name.ilike(pattern)))

        return query

    def _has_related_records(self, model: type[Telemetry] | type[Fault] | type[RecoveryAction] | type[Prediction], charger_id: int) -> bool:
        query = select(func.count()).select_from(model).where(model.charger_id == charger_id)
        return bool(self.db.scalar(query))
