import uuid
from datetime import datetime

from app.models.enums import DeckKind
from app.schemas.common import OutModel


class DeckSlide(OutModel):
    number: int
    title: str
    has_text: bool
    figures: int = 0


class DeckOut(OutModel):
    id: uuid.UUID
    original_name: str
    kind: DeckKind
    size_bytes: int
    slide_count: int
    slides: list[DeckSlide]
    warnings: list[str]
    suggested_colors: list[str]
    created_at: datetime


class Palette(OutModel):
    name: str
    colors: list[str]  # main, second, text, background


class ColorCheck(OutModel):
    readable: bool
    problems: list[str]
