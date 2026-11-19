import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, utcnow


class TemplateFavorite(IdMixin, Base):
    """A slide or lesson template the lecturer marked with the heart (row 230). The template is
    named by its id, so a favourite of an admin template that is withdrawn later is simply not
    listed."""

    __tablename__ = "template_favorites"
    __table_args__ = (
        UniqueConstraint("owner_id", "kind", "template_id", name="uq_template_favorite"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(8))
    template_id: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
