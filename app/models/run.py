import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, JSONVariant, str_enum, utcnow
from app.models.enums import RunStatus


class Run(IdMixin, Base):
    """One pass of the pipeline over a project's slides. Queued by the API, executed by the
    worker process (app/worker.py), which writes progress here while it works."""

    __tablename__ = "runs"

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[RunStatus] = mapped_column(
        str_enum(RunStatus), default=RunStatus.QUEUED, index=True
    )
    # The model the run was sent to, copied from `request` so the admin pages can filter on it.
    model: Mapped[str] = mapped_column(String(120), default="", server_default="", index=True)
    # Everything the pipeline needs: deck, slides, theme and the pipeline settings.
    request: Mapped[dict[str, Any]] = mapped_column(JSONVariant)
    # {"done": 3, "total": 12, "message": "...", "slides": {"1": "pass", ...}, "cost": 0.01}
    progress: Mapped[dict[str, Any]] = mapped_column(JSONVariant, default=dict)
    summary: Mapped[dict[str, Any]] = mapped_column(JSONVariant, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    pipeline_run_id: Mapped[str | None] = mapped_column(String(12), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    worker_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), default=Decimal("0"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
