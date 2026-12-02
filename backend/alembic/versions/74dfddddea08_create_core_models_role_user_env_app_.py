"""create_core_models_role_user_env_app_container

Revision ID: 74dfddddea08
Revises: None
Create Date: 2026-11-10 14:23:02.390453

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '74dfddddea08'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Table environments
    op.create_table(
        'environments',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(length=50), nullable=False),
        sa.Column('description', sa.String(length=255), nullable=True),
        sa.Column('is_production', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "(name = 'production' AND is_production = true) OR (name != 'production' AND is_production = false)",
            name='chk_environment_production_consistency',
        ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_environments_name'), 'environments', ['name'], unique=True)

    # 2. Table roles
    op.create_table(
        'roles',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(length=50), nullable=False),
        sa.Column('description', sa.String(length=255), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_roles_name'), 'roles', ['name'], unique=True)

    # 3. Table applications
    op.create_table(
        'applications',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('environment_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.Enum('PENDING', 'VALIDATED', 'REJECTED', 'INACTIVE', name='application_status_enum', native_enum=False), nullable=False),
        sa.Column('compose_project', sa.String(length=100), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['environment_id'], ['environments.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('compose_project', 'environment_id', name='uq_application_compose_project_environment'),
        sa.UniqueConstraint('name', 'environment_id', name='uq_application_name_environment'),
    )
    op.create_index(op.f('ix_applications_environment_id'), 'applications', ['environment_id'], unique=False)
    op.create_index(op.f('ix_applications_name'), 'applications', ['name'], unique=False)
    op.create_index(op.f('ix_applications_status'), 'applications', ['status'], unique=False)

    # 4. Table users
    op.create_table(
        'users',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('hashed_password', sa.String(length=255), nullable=False),
        sa.Column('full_name', sa.String(length=100), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('role_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['role_id'], ['roles.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_users_email'), 'users', ['email'], unique=True)
    op.create_index(op.f('ix_users_role_id'), 'users', ['role_id'], unique=False)

    # 5. Table containers
    op.create_table(
        'containers',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('docker_id', sa.String(length=64), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('application_id', sa.Integer(), nullable=False),
        sa.Column('image', sa.String(length=255), nullable=False),
        sa.Column('service_name', sa.String(length=100), nullable=True),
        sa.Column('is_monitored', sa.Boolean(), nullable=False),
        sa.Column('is_remediation_allowed', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['application_id'], ['applications.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_containers_application_id'), 'containers', ['application_id'], unique=False)
    op.create_index(op.f('ix_containers_docker_id'), 'containers', ['docker_id'], unique=True)
    op.create_index(op.f('ix_containers_name'), 'containers', ['name'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_containers_name'), table_name='containers')
    op.drop_index(op.f('ix_containers_docker_id'), table_name='containers')
    op.drop_index(op.f('ix_containers_application_id'), table_name='containers')
    op.drop_table('containers')

    op.drop_index(op.f('ix_users_role_id'), table_name='users')
    op.drop_index(op.f('ix_users_email'), table_name='users')
    op.drop_table('users')

    op.drop_index(op.f('ix_applications_status'), table_name='applications')
    op.drop_index(op.f('ix_applications_name'), table_name='applications')
    op.drop_index(op.f('ix_applications_environment_id'), table_name='applications')
    op.drop_table('applications')

    op.drop_index(op.f('ix_roles_name'), table_name='roles')
    op.drop_table('roles')

    op.drop_index(op.f('ix_environments_name'), table_name='environments')
    op.drop_table('environments')
