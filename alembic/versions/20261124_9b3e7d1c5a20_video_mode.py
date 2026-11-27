"""video mode

Video: a fourth project mode, one narrated video for each chapter of a book or deck. The mode
column is a string with a CHECK constraint (app/db/base.str_enum), so the constraint is made again
with the new value, as in the creative mode migration.

Revision ID: 9b3e7d1c5a20
Revises: 8a4d2c6e1f90
Create Date: 2026-11-24 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "9b3e7d1c5a20"
down_revision: str | None = "8a4d2c6e1f90"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = ("slides", "lesson", "creative")
NEW = ("slides", "lesson", "creative", "video")


def _modes(values: tuple[str, ...]) -> str:
    return "mode IN (" + ", ".join(f"'{value}'" for value in values) + ")"


def upgrade() -> None:
    # Batch mode so the same migration also runs on SQLite (tests).
    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint(op.f("ck_projects_projectmode"), type_="check")
        batch.create_check_constraint("projectmode", sa.text(_modes(NEW)))


def downgrade() -> None:
    op.execute("DELETE FROM projects WHERE mode = 'video'")
    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint(op.f("ck_projects_projectmode"), type_="check")
        batch.create_check_constraint("projectmode", sa.text(_modes(OLD)))
