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

    @field_serializer("cost_usd")
    def _money(self, value: Decimal) -> str:
        return f"{value:.2f}"
