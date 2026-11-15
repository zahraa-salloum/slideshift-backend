"""custom templates

Slide and lesson templates made by an admin: a CSS layer, a name and a description, offered
to lecturers once published. The check of the CSS is kept with it.

Revision ID: 7e2b9c4d1a55
Revises: c3a91e5d7b20
Create Date: 2026-11-15 21:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "7e2b9c4d1a55"
down_revision: str | None = "c3a91e5d7b20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "custom_templates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("key", sa.String(40), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("description", sa.String(240), nullable=False, server_default=""),
        sa.Column("css", sa.Text(), nullable=False, server_default=""),
        sa.Column("published_css", sa.Text(), nullable=True),
        sa.Column(
            "check",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=True,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_custom_templates_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_custom_templates")),
        sa.UniqueConstraint("kind", "key", name="uq_custom_templates_kind_key"),
    )


def downgrade() -> None:
    op.drop_table("custom_templates")
