"""add_chaos_scenarios_and_runs

Lot 4.1 — Chaos Lab (cahier des charges §5.12, §6.1).

Revision ID: e5f7b9c13d46
Revises: d4e6a8b02c35
Create Date: 2026-12-15 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e5f7b9c13d46'
down_revision: Union[str, None] = 'd4e6a8b02c35'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'chaos_scenarios',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('code', sa.String(length=50), nullable=False),
        sa.Column('label', sa.String(length=50), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('description', sa.String(length=500), nullable=False),
        sa.Column('target_service', sa.String(length=100), nullable=False),
        sa.Column('method', sa.String(length=32), nullable=False),
        sa.Column('min_duration_seconds', sa.Float(), nullable=False),
        sa.Column('max_duration_seconds', sa.Float(), nullable=False),
        sa.Column('parameter_bounds', sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_chaos_scenarios_code'), 'chaos_scenarios', ['code'], unique=True)

    op.create_table(
        'chaos_runs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('scenario_id', sa.Integer(), nullable=False),
        sa.Column('container_id', sa.Integer(), nullable=False),
        sa.Column('requested_by_id', sa.Integer(), nullable=True),
        sa.Column('campaign', sa.String(length=64), nullable=True),
        sa.Column('label', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('seed', sa.Integer(), nullable=False),
        sa.Column('duration_seconds', sa.Float(), nullable=False),
        sa.Column('parameters', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('fault_started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('fault_ended_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('recovered_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('error', sa.String(length=500), nullable=True),
        sa.ForeignKeyConstraint(['scenario_id'], ['chaos_scenarios.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['container_id'], ['containers.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['requested_by_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_chaos_runs_scenario_id'), 'chaos_runs', ['scenario_id'])
    op.create_index(op.f('ix_chaos_runs_container_id'), 'chaos_runs', ['container_id'])
    op.create_index(op.f('ix_chaos_runs_campaign'), 'chaos_runs', ['campaign'])
    op.create_index(op.f('ix_chaos_runs_label'), 'chaos_runs', ['label'])
    op.create_index(op.f('ix_chaos_runs_status'), 'chaos_runs', ['status'])
    op.create_index('ix_chaos_runs_fault_started', 'chaos_runs', ['fault_started_at'])


def downgrade() -> None:
    op.drop_index('ix_chaos_runs_fault_started', table_name='chaos_runs')
    op.drop_index(op.f('ix_chaos_runs_status'), table_name='chaos_runs')
    op.drop_index(op.f('ix_chaos_runs_label'), table_name='chaos_runs')
    op.drop_index(op.f('ix_chaos_runs_campaign'), table_name='chaos_runs')
    op.drop_index(op.f('ix_chaos_runs_container_id'), table_name='chaos_runs')
    op.drop_index(op.f('ix_chaos_runs_scenario_id'), table_name='chaos_runs')
    op.drop_table('chaos_runs')
    op.drop_index(op.f('ix_chaos_scenarios_code'), table_name='chaos_scenarios')
    op.drop_table('chaos_scenarios')
