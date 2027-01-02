"""add job location restriction fields

Revision ID: 0006
Revises: 0005
Create Date: 2027-01-02 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column("eligible_countries", sa.JSON(), nullable=True),
    )
    op.add_column(
        "jobs",
        sa.Column("work_authorization_required", sa.Boolean(), nullable=True),
    )
    op.add_column(
        "jobs",
        sa.Column("sponsorship_available", sa.Boolean(), nullable=True),
    )
    op.add_column(
        "jobs",
        sa.Column("timezone_restrictions", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("jobs", "timezone_restrictions")
    op.drop_column("jobs", "sponsorship_available")
    op.drop_column("jobs", "work_authorization_required")
    op.drop_column("jobs", "eligible_countries")
