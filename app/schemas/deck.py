import uuid
from datetime import datetime

from app.models.enums import DeckKind
from app.schemas.common import OutModel


class DeckSlide(OutModel):
    number: int
    title: str
    has_text: bool
    figures: int = 0
    # About how many slides this page becomes in slides mode: 1, or more for a full PDF page.
    becomes: int = 1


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
    # For the slide pictures (<img> can not send the bearer token). Lasts 30 minutes;
    # reading the deck again gives a new one.
    picture_token: str = ""


class Palette(OutModel):
    name: str
    colors: list[str]  # main, second, text, background


class ColorCheck(OutModel):
    readable: bool
    problems: list[str]
