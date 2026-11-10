import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, JSONVariant, str_enum, utcnow
from app.models.enums import DeckKind


class Deck(IdMixin, Base):
    """An uploaded slide deck. The parsed slides live on disk under the pipeline's storage
    folder (`storage_id`). This row holds what the wizard needs without reading the files."""

    __tablename__ = "decks"

    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # The pipeline's own 12 character id, the folder name under data/decks.
    storage_id: Mapped[str] = mapped_column(String(12), unique=True)
    original_name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[DeckKind] = mapped_column(str_enum(DeckKind))
    size_bytes: Mapped[int] = mapped_column(Integer)
    slide_count: Mapped[int] = mapped_column(Integer)
    # [{"number": 1, "title": "...", "has_text": true}]
    slides: Mapped[list[dict[str, Any]]] = mapped_column(JSONVariant)
    warnings: Mapped[list[str]] = mapped_column(JSONVariant)
    # Four colours guessed from the slides: main, second, text, background.
    suggested_colors: Mapped[list[str]] = mapped_column(JSONVariant)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
