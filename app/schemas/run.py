import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import field_serializer

from app.models.enums import RunStatus
from app.schemas.common import OutModel

SlideState = Literal["waiting", "working", "pass", "review", "fail"]


class RunSlide(OutModel):
    number: int
    state: SlideState


class CreativeProgress(OutModel):
    """Creative slides, once the plan is made: new slides planned, lines of the deck on them, and
    the AI pictures planned out of the most allowed."""

    planned: int
    lines: int
    placed: int
    pictures: int
    allowed: int


class RunOut(OutModel):
    id: uuid.UUID
    project_id: uuid.UUID
    status: RunStatus
    done: int
    total: int
    message: str
    slides: list[RunSlide]
    passed: int
    review: int
    failed: int
    cost_usd: Decimal
    error: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    # AI pictures are made at the end of this run (the processing page shows the step).
    ai_pictures: bool = False
    creative: CreativeProgress | None = None

    @field_serializer("cost_usd")
    def _money(self, value: Decimal) -> str:
        return f"{value:.2f}"
