"""template card colors

The palette an admin saves with a template, for its card in the template lists (row 232).

Revision ID: 8a4d2c6e1f90
Revises: 3c7f1b2e8d64
Create Date: 2026-11-19 11:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "8a4d2c6e1f90"
down_revision: str | None = "3c7f1b2e8d64"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("custom_templates") as batch:
        batch.add_column(
            sa.Column(
                "colors",
                sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
                nullable=True,
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("custom_templates") as batch:
        batch.drop_column("colors")
