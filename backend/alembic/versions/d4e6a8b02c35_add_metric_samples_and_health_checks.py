"""add_metric_samples_and_health_checks

Lot 3.2 — collecte (cahier des charges §5.4, §6.2).

Revision ID: d4e6a8b02c35
Revises: c3d5f7a91b24
Create Date: 2026-12-02 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd4e6a8b02c35'
down_revision: Union[str, None] = 'c3d5f7a91b24'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'metric_samples',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('container_id', sa.Integer(), nullable=False),
        sa.Column('collected_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('error', sa.String(length=500), nullable=True),
        sa.Column('state', sa.String(length=32), nullable=True),
        sa.Column('health', sa.String(length=32), nullable=True),
        sa.Column('restart_count', sa.Integer(), nullable=True),
        sa.Column('exit_code', sa.Integer(), nullable=True),
        sa.Column('oom_killed', sa.Boolean(), nullable=True),
        sa.Column('cpu_percent', sa.Float(), nullable=True),
        sa.Column('memory_usage_bytes', sa.BigInteger(), nullable=True),
        sa.Column('memory_limit_bytes', sa.BigInteger(), nullable=True),
        sa.Column('memory_percent', sa.Float(), nullable=True),
        sa.Column('log_error_count', sa.Integer(), nullable=True),
        sa.Column('log_exception_count', sa.Integer(), nullable=True),
        sa.Column('log_connection_refused_count', sa.Integer(), nullable=True),
        sa.Column('log_timeout_count', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['container_id'], ['containers.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_metric_samples_container_collected', 'metric_samples', ['container_id', 'collected_at'])

    op.create_table(
        'health_check_results',
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('container_id', sa.Integer(), nullable=False),
        sa.Column('checked_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('url', sa.String(length=255), nullable=False),
        sa.Column('success', sa.Boolean(), nullable=False),
        sa.Column('status_code', sa.Integer(), nullable=True),
        sa.Column('latency_ms', sa.Float(), nullable=True),
        sa.Column('error', sa.String(length=500), nullable=True),
        sa.Column('dependencies', sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(['container_id'], ['containers.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_health_check_results_container_checked', 'health_check_results', ['container_id', 'checked_at']
    )


def downgrade() -> None:
    op.drop_index('ix_health_check_results_container_checked', table_name='health_check_results')
    op.drop_table('health_check_results')
    op.drop_index('ix_metric_samples_container_collected', table_name='metric_samples')
    op.drop_table('metric_samples')
