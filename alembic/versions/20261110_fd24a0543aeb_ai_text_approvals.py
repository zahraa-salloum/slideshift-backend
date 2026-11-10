"""ai text approvals

Revision ID: fd24a0543aeb
Revises: a100640a3e6d
Create Date: 2026-11-10 14:55:03.162376
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "fd24a0543aeb"
down_revision: str | None = "a100640a3e6d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_text_approvals",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("text_hash", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"],
            ["users.id"],
            name=op.f("fk_ai_text_approvals_owner_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_ai_text_approvals_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_text_approvals")),
        sa.UniqueConstraint("project_id", "text_hash", name="uq_ai_text_project_hash"),
    )
    op.create_index(
        op.f("ix_ai_text_approvals_owner_id"), "ai_text_approvals", ["owner_id"], unique=False
    )
    op.create_index(
        op.f("ix_ai_text_approvals_project_id"), "ai_text_approvals", ["project_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_ai_text_approvals_project_id"), table_name="ai_text_approvals")
    op.drop_index(op.f("ix_ai_text_approvals_owner_id"), table_name="ai_text_approvals")
    op.drop_table("ai_text_approvals")
