import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, utcnow

SETTINGS_ROW = 1


class AppSettings(Base):
    """What the admin chose on the Models page. One row. A None column falls back to the
    server settings (environment), so a fresh install works before an admin saves anything."""

    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=SETTINGS_ROW)
    pipeline_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    image_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    monthly_limit_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
