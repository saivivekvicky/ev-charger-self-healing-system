"""add_alerts_and_notifications

Revision ID: 9b3a5f2c1e77
Revises: f3c6b8a2d4ef
Create Date: 2026-12-19 10:40:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "9b3a5f2c1e77"
down_revision: Union[str, Sequence[str], None] = "f3c6b8a2d4ef"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "alerts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("charger_id", sa.Integer(), nullable=True),
        sa.Column("fault_id", sa.Integer(), nullable=True),
        sa.Column("recovery_action_id", sa.Integer(), nullable=True),
        sa.Column(
            "category",
            sa.Enum(
                "CHARGER_OFFLINE",
                "CHARGER_OVERHEATING",
                "LOW_VOLTAGE",
                "OVERCURRENT",
                "COMMUNICATION_FAILURE",
                "POWER_FLUCTUATION",
                "CRITICAL_FAULT",
                "RECOVERY_FAILED",
                "RECOVERY_SUCCESS",
                "SYSTEM_WARNING",
                name="alert_category_enum",
            ),
            nullable=False,
        ),
        sa.Column("severity", sa.Enum("INFO", "WARNING", "CRITICAL", name="alert_severity_enum"), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("ACTIVE", "ACKNOWLEDGED", "RESOLVED", name="alert_status_enum"),
            nullable=False,
            server_default="ACTIVE",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_details", sa.Text(), nullable=True),
        sa.Column("dedup_key", sa.String(length=255), nullable=True),
        sa.Column("metadata", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["charger_id"], ["chargers.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["fault_id"], ["faults.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["recovery_action_id"], ["recovery_actions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index("ix_alerts_charger_created", "alerts", ["charger_id", "created_at"], unique=False)
    op.create_index("ix_alerts_fault", "alerts", ["fault_id"], unique=False)
    op.create_index("ix_alerts_recovery_action", "alerts", ["recovery_action_id"], unique=False)
    op.create_index("ix_alerts_status", "alerts", ["status"], unique=False)
    op.create_index("ix_alerts_severity", "alerts", ["severity"], unique=False)
    op.create_index("ix_alerts_category", "alerts", ["category"], unique=False)
    op.create_index("ix_alerts_status_category", "alerts", ["status", "category"], unique=False)

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("alert_id", sa.Integer(), nullable=False),
        sa.Column("charger_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column(
            "severity",
            sa.Enum("INFO", "WARNING", "CRITICAL", name="alert_severity_enum", create_type=False),
            nullable=False,
        ),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["alert_id"], ["alerts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["charger_id"], ["chargers.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index("ix_notifications_created", "notifications", ["created_at"], unique=False)
    op.create_index("ix_notifications_is_read", "notifications", ["is_read"], unique=False)
    op.create_index("ix_notifications_alert", "notifications", ["alert_id"], unique=False)
    op.create_index("ix_notifications_charger", "notifications", ["charger_id"], unique=False)
    op.create_index("ix_notifications_read_created", "notifications", ["is_read", "created_at"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_notifications_read_created", table_name="notifications")
    op.drop_index("ix_notifications_charger", table_name="notifications")
    op.drop_index("ix_notifications_alert", table_name="notifications")
    op.drop_index("ix_notifications_is_read", table_name="notifications")
    op.drop_index("ix_notifications_created", table_name="notifications")
    op.drop_table("notifications")

    op.drop_index("ix_alerts_status_category", table_name="alerts")
    op.drop_index("ix_alerts_category", table_name="alerts")
    op.drop_index("ix_alerts_severity", table_name="alerts")
    op.drop_index("ix_alerts_status", table_name="alerts")
    op.drop_index("ix_alerts_recovery_action", table_name="alerts")
    op.drop_index("ix_alerts_fault", table_name="alerts")
    op.drop_index("ix_alerts_charger_created", table_name="alerts")
    op.drop_table("alerts")

    op.execute("DROP TYPE IF EXISTS alert_status_enum")
    op.execute("DROP TYPE IF EXISTS alert_category_enum")
    op.execute("DROP TYPE IF EXISTS alert_severity_enum")
