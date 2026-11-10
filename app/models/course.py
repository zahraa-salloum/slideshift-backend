import uuid
from typing import Any

from sqlalchemy import ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, JSONVariant, TimestampMixin


class Course(IdMixin, TimestampMixin, Base):
    """A workspace. Every project belongs to one course and starts from its defaults."""

    __tablename__ = "courses"
    __table_args__ = (
        UniqueConstraint("owner_id", "code", "term", name="uq_courses_owner_code_term"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(120))
    term: Mapped[str] = mapped_column(String(32))
    # Four locked theme colours (primary, secondary, text, background) as #rrggbb.
    colors: Mapped[list[str]] = mapped_column(JSONVariant)
    # Look, lesson template, font and AI options for new projects. Validated by
    # `CourseDefaults` before it is stored.
    defaults: Mapped[dict[str, Any]] = mapped_column(JSONVariant)
