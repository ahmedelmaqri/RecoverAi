"""add_remediation_and_audit

Lot 6 — Diagnostic en ligne, remédiation contrôlée et audit (cahier des charges §5.7 à §5.11, §6.1).

Revision ID: a7b9d1e35f68
Revises: f6a8c0d24e57
Create Date: 2026-12-23 11:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7b9d1e35f68'
down_revision: Union[str, None] = 'f6a8c0d24e57'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _at(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        'diagnoses',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('incident_id', sa.Integer(), nullable=False),
        _at('created_at', nullable=False),
        sa.Column('cause', sa.String(length=50), nullable=True),
        sa.Column('score', sa.Float(), nullable=True),
        sa.Column('uncertain', sa.Boolean(), nullable=False),
        sa.Column('message', sa.String(length=300), nullable=False),
        sa.Column('alternatives', sa.JSON(), nullable=False),
        sa.Column('evidence', sa.JSON(), nullable=False),
        sa.Column('top_features', sa.JSON(), nullable=False),
        sa.Column('model_version', sa.String(length=100), nullable=True),
        sa.ForeignKeyConstraint(['incident_id'], ['incidents.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_diagnoses_incident_id'), 'diagnoses', ['incident_id'])

    op.create_table(
        'remediation_actions',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('code', sa.String(length=50), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('description', sa.String(length=500), nullable=False),
        sa.Column('risk_level', sa.String(length=16), nullable=False),
        sa.Column('preconditions', sa.JSON(), nullable=False),
        sa.Column('timeout_seconds', sa.Integer(), nullable=False),
        sa.Column('max_attempts', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_remediation_actions_code'), 'remediation_actions', ['code'], unique=True)

    op.create_table(
        'remediation_executions',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('incident_id', sa.Integer(), nullable=False),
        sa.Column('action_id', sa.Integer(), nullable=False),
        sa.Column('container_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('risk_level', sa.String(length=16), nullable=False),
        sa.Column('origin', sa.String(length=16), nullable=False),
        sa.Column('requested_by_id', sa.Integer(), nullable=True),
        _at('requested_at', nullable=False),
        _at('approved_at'),
        _at('started_at'),
        _at('executed_at'),
        _at('recovered_at'),
        _at('finished_at'),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('logs', sa.JSON(), nullable=False),
        sa.Column('error', sa.String(length=500), nullable=True),
        sa.ForeignKeyConstraint(['incident_id'], ['incidents.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['action_id'], ['remediation_actions.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['container_id'], ['containers.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['requested_by_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    for column in ('incident_id', 'container_id', 'status'):
        op.create_index(op.f(f'ix_remediation_executions_{column}'), 'remediation_executions', [column])

    op.create_table(
        'approvals',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('execution_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        _at('created_at', nullable=False),
        _at('decided_at'),
        sa.Column('decided_by_id', sa.Integer(), nullable=True),
        sa.Column('comment', sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(['execution_id'], ['remediation_executions.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['decided_by_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('execution_id'),
    )
    op.create_index(op.f('ix_approvals_status'), 'approvals', ['status'])

    op.create_table(
        'recovery_verifications',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('execution_id', sa.Integer(), nullable=False),
        _at('started_at', nullable=False),
        _at('finished_at', nullable=False),
        sa.Column('recovered', sa.Boolean(), nullable=False),
        sa.Column('checks', sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(['execution_id'], ['remediation_executions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('execution_id'),
    )

    op.create_table(
        'audit_logs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        _at('created_at', nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('user_email', sa.String(length=255), nullable=True),
        sa.Column('action', sa.String(length=64), nullable=False),
        sa.Column('target_type', sa.String(length=32), nullable=True),
        sa.Column('target_id', sa.Integer(), nullable=True),
        sa.Column('details', sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    for column in ('created_at', 'user_id', 'action'):
        op.create_index(op.f(f'ix_audit_logs_{column}'), 'audit_logs', [column])

    if op.get_bind().dialect.name == 'postgresql':
        op.execute("""
            CREATE FUNCTION audit_logs_append_only() RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'audit_logs est en ajout seul (% refusé)', TG_OP;
            END;
            $$ LANGUAGE plpgsql
        """)
        op.execute("""
            CREATE TRIGGER audit_logs_append_only
            BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_logs
            FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_append_only()
        """)


def downgrade() -> None:
    op.drop_table('audit_logs')
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('DROP FUNCTION IF EXISTS audit_logs_append_only()')
    op.drop_table('recovery_verifications')
    op.drop_table('approvals')
    op.drop_table('remediation_executions')
    op.drop_table('remediation_actions')
    op.drop_table('diagnoses')
