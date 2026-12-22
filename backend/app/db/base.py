"""Metadata registry for Alembic autogeneration."""

from app.db.database import Base

# Import all ORM models so SQLAlchemy metadata is fully populated.
from app.models import Alert, Charger, Fault, Notification, Prediction, RecoveryAction, Telemetry

__all__ = ["Base", "Alert", "Charger", "Fault", "Notification", "Prediction", "RecoveryAction", "Telemetry"]
