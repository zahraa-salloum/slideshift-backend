"""account and admin

Profile fields and photo, a model per lecturer, the admin settings row, and the model of
each run (copied out of its request so runs can be filtered by model).

Revision ID: c3a91e5d7b20
Revises: fd24a0543aeb
Create Date: 2026-11-11 09:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c3a91e5d7b20"
down_revision: str | None = "fd24a0543aeb"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("university", sa.String(120), nullable=False, server_default=""))
        batch.add_column(sa.Column("department", sa.String(120), nullable=False, server_default=""))
        batch.add_column(sa.Column("pipeline_model", sa.String(120), nullable=True))
        batch.add_column(
            sa.Column("has_photo", sa.Boolean(), nullable=False, server_default=sa.false())
        )

    op.create_table(
        "user_photos",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("png", sa.LargeBinary(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_photos_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_photos")),
    )

    op.create_table(
        "app_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("pipeline_model", sa.String(120), nullable=True),
        sa.Column("image_model", sa.String(120), nullable=True),
        sa.Column("monthly_limit_usd", sa.Numeric(10, 2), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_app_settings_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_settings")),
    )

    with op.batch_alter_table("runs") as batch:
        batch.add_column(sa.Column("model", sa.String(120), nullable=False, server_default=""))
        batch.create_index(op.f("ix_runs_model"), ["model"], unique=False)

    # Existing runs: copy the model out of the stored request.
    runs = sa.table(
        "runs", sa.column("id", sa.Uuid()), sa.column("request", sa.JSON()), sa.column("model")
    )
    bind = op.get_bind()
    for run_id, request in bind.execute(sa.select(runs.c.id, runs.c.request)).all():
        model = str((request or {}).get("model") or "")[:120]
        if model:
            bind.execute(runs.update().where(runs.c.id == run_id).values(model=model))


def downgrade() -> None:
    with op.batch_alter_table("runs") as batch:
        batch.drop_index(op.f("ix_runs_model"))
        batch.drop_column("model")
    op.drop_table("app_settings")
    op.drop_table("user_photos")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("has_photo")
        batch.drop_column("pipeline_model")
        batch.drop_column("department")
        batch.drop_column("university")
