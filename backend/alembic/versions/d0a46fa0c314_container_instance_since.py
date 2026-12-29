"""Début des mesures de l’instance Docker courante, renseigné à la découverte."""
import sqlalchemy as sa
from alembic import op

revision = "d0a46fa0c314"
down_revision = "c9d1f3a57b02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("containers", sa.Column("instance_since", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("containers", "instance_since")
