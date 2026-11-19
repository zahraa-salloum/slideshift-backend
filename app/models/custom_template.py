import uuid
from typing import Any

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, JSONVariant, TimestampMixin


class CustomTemplate(IdMixin, TimestampMixin, Base):
    """A slide or lesson template made by an admin: a CSS layer over the built in stylesheet
    (pipeline/templates.py). `css` is the draft being edited; `published_css` is what lecturers
    get (None: not offered). Publishing copies the draft, and only when its last check passed
    for exactly that CSS, so editing a published template never changes it until it is checked."""

    __tablename__ = "custom_templates"
    __table_args__ = (UniqueConstraint("kind", "key", name="uq_custom_templates_kind_key"),)

    kind: Mapped[str] = mapped_column(String(16))  # "slides" or "lesson"
    key: Mapped[str] = mapped_column(String(40))  # the id lecturers' projects store, "ribbon"
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(String(240), default="")
    css: Mapped[str] = mapped_column(Text, default="")
    published_css: Mapped[str | None] = mapped_column(Text, nullable=True)
    # main, second, text, background: the palette its card shows in the template lists (row 232).
    # None: the card shows SlideShift's colours.
    colors: Mapped[list[str] | None] = mapped_column(JSONVariant, nullable=True)
    # The last check: {"css_hash", "passed", "problems": [...], "checked_at"}.
    check: Mapped[dict[str, Any] | None] = mapped_column(JSONVariant, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
