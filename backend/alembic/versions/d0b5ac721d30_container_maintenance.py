"""Maintenance déclarée par conteneur et reprise de la surveillance."""
import sqlalchemy as sa
from alembic import op

revision = "d0b5ac721d30"
down_revision = "d0a46fa0c314"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("containers", sa.Column("maintenance", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("containers", sa.Column("monitoring_resumed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.execute("UPDATE incidents SET status='INVESTIGATING' WHERE status='MAINTENANCE'")
    op.execute("UPDATE incidents SET status='CLOSED' WHERE status='OBSOLETE'")
    op.drop_column("containers", "monitoring_resumed_at")
    op.drop_column("containers", "maintenance")
