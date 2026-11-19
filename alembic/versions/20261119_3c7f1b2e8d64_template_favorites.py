"""template favorites

The slide and lesson templates a lecturer marked with the heart (row 230).

Revision ID: 3c7f1b2e8d64
Revises: 5d1e8a2f9c40
Create Date: 2026-11-19 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "3c7f1b2e8d64"
down_revision: str | None = "5d1e8a2f9c40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "template_favorites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("template_id", sa.String(length=40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_template_favorites_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_template_favorites")),
        sa.UniqueConstraint("owner_id", "kind", "template_id", name="uq_template_favorite"),
    )
    op.create_index(
        op.f("ix_template_favorites_owner_id"), "template_favorites", ["owner_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_template_favorites_owner_id"), table_name="template_favorites")
    op.drop_table("template_favorites")
