"""add_environment_remediation_policy

Ajoute la politique de remédiation par environnement (cahier des charges §5.2) :
auto_remediate_low_risk = true pour development et testing, false pour production.

Revision ID: b2c4e6f80a12
Revises: 74dfddddea08
Create Date: 2026-12-02 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b2c4e6f80a12'
down_revision: Union[str, None] = '74dfddddea08'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'environments',
        sa.Column('auto_remediate_low_risk', sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.execute(
        "UPDATE environments SET auto_remediate_low_risk = true "
        "WHERE name IN ('development', 'testing')"
    )
    op.create_check_constraint(
        'chk_environment_production_no_auto_remediation',
        'environments',
        "is_production = false OR auto_remediate_low_risk = false",
    )


def downgrade() -> None:
    op.drop_constraint('chk_environment_production_no_auto_remediation', 'environments', type_='check')
    op.drop_column('environments', 'auto_remediate_low_risk')
