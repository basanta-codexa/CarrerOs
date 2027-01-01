"""add application eligibility override fields

Revision ID: 0005
Revises: 0004
Create Date: 2027-01-01 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "applications",
        sa.Column(
            "eligibility_override_acknowledged",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "applications",
        sa.Column("eligibility_override_reason", sa.Text(), nullable=True),
    )
    op.add_column(
        "applications",
        sa.Column(
            "eligibility_override_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("applications", "eligibility_override_at")
    op.drop_column("applications", "eligibility_override_reason")
    op.drop_column("applications", "eligibility_override_acknowledged")
