"""Suivi de lecture des notifications par utilisateur."""
import sqlalchemy as sa
from alembic import op

revision = "b8c0e2f46a91"
down_revision = "a7b9d1e35f68"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notification_reads",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("event_id", sa.Integer(), sa.ForeignKey("incident_events.id", ondelete="CASCADE"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("notification_reads")
