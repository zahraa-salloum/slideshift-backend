import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, utcnow


class AiTextApproval(IdMixin, Base):
    """The lecturer approved one piece of AI written text in a project.

    The pipeline labels AI text and lists it; approving is the lecturer's decision, kept
    here. The text is matched by a hash of its kind and wording, so if an edit changes the
    wording, the new text needs approving again.
    """

    __tablename__ = "ai_text_approvals"
    __table_args__ = (UniqueConstraint("project_id", "text_hash", name="uq_ai_text_project_hash"),)

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    text_hash: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
