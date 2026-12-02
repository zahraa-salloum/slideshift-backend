"""pdf to slides mode

PDF to slides: a fifth project mode, Slides where a PDF page too full for one slide becomes several
(pipeline/split.py). The mode column is a string with a CHECK constraint (app/db/base.str_enum), so
the
constraint is made again with the new value, as in the video mode migration.

Revision ID: b2c4e6a8d0f1
Revises: 9b3e7d1c5a20
Create Date: 2026-11-28 20:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b2c4e6a8d0f1"
down_revision: str | None = "9b3e7d1c5a20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = ("slides", "lesson", "creative", "video")
NEW = ("slides", "lesson", "creative", "video", "pdf_slides")


def _modes(values: tuple[str, ...]) -> str:
    return "mode IN (" + ", ".join(f"'{value}'" for value in values) + ")"


def upgrade() -> None:
    # Batch mode so the same migration also runs on SQLite (tests).
    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint(op.f("ck_projects_projectmode"), type_="check")
        batch.create_check_constraint("projectmode", sa.text(_modes(NEW)))


def downgrade() -> None:
    op.execute("DELETE FROM projects WHERE mode = 'pdf_slides'")
    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint(op.f("ck_projects_projectmode"), type_="check")
        batch.create_check_constraint("projectmode", sa.text(_modes(OLD)))
