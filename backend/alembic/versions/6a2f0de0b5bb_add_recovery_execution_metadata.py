"""add_recovery_execution_metadata

Revision ID: 6a2f0de0b5bb
Revises: 1dcc1d170e55
Create Date: 2026-12-18 17:20:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "6a2f0de0b5bb"
down_revision: Union[str, Sequence[str], None] = "1dcc1d170e55"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("recovery_actions", sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("recovery_actions", sa.Column("max_retries", sa.Integer(), nullable=False, server_default="3"))
    op.add_column("recovery_actions", sa.Column("verification_result", sa.Boolean(), nullable=True))
    op.add_column("recovery_actions", sa.Column("execution_message", sa.Text(), nullable=True))
    op.add_column("recovery_actions", sa.Column("error_details", sa.Text(), nullable=True))
    op.add_column("recovery_actions", sa.Column("trigger_source", sa.String(length=32), nullable=True))
    op.add_column("recovery_actions", sa.Column("timeout_seconds", sa.Integer(), nullable=False, server_default="30"))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("recovery_actions", "timeout_seconds")
    op.drop_column("recovery_actions", "trigger_source")
    op.drop_column("recovery_actions", "error_details")
    op.drop_column("recovery_actions", "execution_message")
    op.drop_column("recovery_actions", "verification_result")
    op.drop_column("recovery_actions", "max_retries")
    op.drop_column("recovery_actions", "retry_count")
