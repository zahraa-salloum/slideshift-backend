"""creative mode

Creative slides: a third project mode. The mode column is a string with a CHECK constraint
(app/db/base.str_enum), so the constraint is made again with the new value.

Revision ID: 5d1e8a2f9c40
Revises: 7e2b9c4d1a55
Create Date: 2026-11-17 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "5d1e8a2f9c40"
down_revision: str | None = "7e2b9c4d1a55"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = ("slides", "lesson")
NEW = ("slides", "lesson", "creative")


def _modes(values: tuple[str, ...]) -> str:
    return "mode IN (" + ", ".join(f"'{value}'" for value in values) + ")"


def upgrade() -> None:
    # Batch mode so the same migration also runs on SQLite (tests).
    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint(op.f("ck_projects_projectmode"), type_="check")
        batch.create_check_constraint("projectmode", sa.text(_modes(NEW)))


def downgrade() -> None:
    op.execute("DELETE FROM projects WHERE mode = 'creative'")
    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint(op.f("ck_projects_projectmode"), type_="check")
        batch.create_check_constraint("projectmode", sa.text(_modes(OLD)))
