"""${message}

Revision ID: ${down_revision}
Revises: ${up_revision}
Create Date: ${create_date}

"""
from typing import Union

from alembic import op
import sqlalchemy as sa
${imports if imports else ""}

# revision identifiers, used by Alembic.
revision: str = ${repr(up_revision)}
down_revision: Union[str, None] = ${repr(down_revision)}
branch_labels: Union[str, Sequence[str], None] = ${repr(branch_labels)}
depends_on: Union[str, Sequence[str], None] = ${repr(depends_on)}


def upgrade() -> None:
    ${message}

    pass


def downgrade() -> None:
    pass
