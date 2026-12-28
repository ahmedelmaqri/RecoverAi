"""Réglages globaux modifiables depuis l'administration."""
import sqlalchemy as sa
from alembic import op

revision = "c9d1f3a57b02"
down_revision = "b8c0e2f46a91"
branch_labels = None
depends_on = None


def upgrade() -> None:
    settings = op.create_table(
        "platform_settings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("overrides", sa.JSON(), nullable=False),
        sa.CheckConstraint("id = 1", name="chk_platform_settings_singleton"),
    )
    op.bulk_insert(settings, [{"id": 1, "overrides": {}}])


def downgrade() -> None:
    op.drop_table("platform_settings")
