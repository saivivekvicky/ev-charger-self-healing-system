"""add_charger_status_history

Revision ID: f3c6b8a2d4ef
Revises: 6a2f0de0b5bb
Create Date: 2026-12-18 18:20:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "f3c6b8a2d4ef"
down_revision: Union[str, Sequence[str], None] = "6a2f0de0b5bb"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "charger_status_history",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("charger_id", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "ONLINE",
                "OFFLINE",
                "WARNING",
                "FAULTY",
                "RECOVERING",
                name="charger_status_enum",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("source", sa.String(length=32), nullable=False, server_default="HEALTH_EVAL"),
        sa.ForeignKeyConstraint(["charger_id"], ["chargers.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_charger_status_history_charger_time",
        "charger_status_history",
        ["charger_id", "changed_at"],
        unique=False,
    )
    op.create_index("ix_charger_status_history_status", "charger_status_history", ["status"], unique=False)
    op.create_index("ix_recovery_actions_status", "recovery_actions", ["status"], unique=False)
    op.create_index("ix_recovery_actions_started_at", "recovery_actions", ["started_at"], unique=False)
    op.create_index("ix_faults_type_detected", "faults", ["fault_type", "detected_at"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_charger_status_history_status", table_name="charger_status_history")
    op.drop_index("ix_charger_status_history_charger_time", table_name="charger_status_history")
    op.drop_index("ix_faults_type_detected", table_name="faults")
    op.drop_index("ix_recovery_actions_started_at", table_name="recovery_actions")
    op.drop_index("ix_recovery_actions_status", table_name="recovery_actions")
    op.drop_table("charger_status_history")
