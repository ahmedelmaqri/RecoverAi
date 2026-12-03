"""add_container_discovery_fields

Lot 2.2 — découverte Docker (cahier des charges §5.3, §4.3, §6.1) :
état observé des conteneurs, drapeau is_chaos_target et contrainte
« la remédiation exige le monitoring ».

Revision ID: c3d5f7a91b24
Revises: b2c4e6f80a12
Create Date: 2026-12-02 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c3d5f7a91b24'
down_revision: Union[str, None] = 'b2c4e6f80a12'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('containers', sa.Column('state', sa.String(length=32), server_default='unknown', nullable=False))
    op.add_column('containers', sa.Column('health', sa.String(length=32), nullable=True))
    op.add_column('containers', sa.Column('restart_count', sa.Integer(), server_default='0', nullable=False))
    op.add_column('containers', sa.Column('ports', sa.JSON(), server_default='[]', nullable=False))
    op.add_column('containers', sa.Column('labels', sa.JSON(), server_default='{}', nullable=False))
    op.add_column('containers', sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('containers', sa.Column('is_chaos_target', sa.Boolean(), server_default=sa.false(), nullable=False))
    # Données antérieures éventuellement incohérentes : on retire la remédiation plutôt que d'activer le monitoring.
    op.execute("UPDATE containers SET is_remediation_allowed = false WHERE is_monitored = false")
    op.create_check_constraint(
        'chk_container_remediation_requires_monitoring',
        'containers',
        "is_remediation_allowed = false OR is_monitored = true",
    )


def downgrade() -> None:
    op.drop_constraint('chk_container_remediation_requires_monitoring', 'containers', type_='check')
    op.drop_column('containers', 'is_chaos_target')
    op.drop_column('containers', 'last_seen_at')
    op.drop_column('containers', 'labels')
    op.drop_column('containers', 'ports')
    op.drop_column('containers', 'restart_count')
    op.drop_column('containers', 'health')
    op.drop_column('containers', 'state')
