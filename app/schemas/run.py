import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import field_serializer

from app.models.enums import RunStatus
from app.schemas.common import OutModel

# planned: a slide of a lecture part already planned, checked when the parts are joined.
SlideState = Literal["waiting", "working", "planned", "pass", "review", "fail"]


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


class LessonProgress(OutModel):
    """A lecture, planned part by part: how many parts, how many are done, the one in hand, and
    whether it is being planned, repaired, or the parts are being joined and checked as one page."""

    parts: int
    done: int
    part: int
    stage: Literal["plan", "repair", "join", "done"]
    # The slides of the part in hand (0 before the first part).
    first: int = 0
    last: int = 0


class FiguresProgress(OutModel):
    """The figures read and rebuilt before any slide or lecture part is made (row 313)."""

    done: int
    total: int


class VideoChapterProgress(OutModel):
    """One chapter of a video run: its pages, its state, and the step it is on (plan the lesson,
    write the script, make the voice and frames, make the MP4)."""

    number: int
    title: str
    first: int
    last: int
    state: Literal["waiting", "working", "pass", "review", "fail"]
    stage: Literal["", "plan", "script", "voice", "animation", "video", "done"] = ""


class VideoProgress(OutModel):
    chapters: list[VideoChapterProgress]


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
    lesson: LessonProgress | None = None
    figures: FiguresProgress | None = None
    video: VideoProgress | None = None

    @field_serializer("cost_usd")
    def _money(self, value: Decimal) -> str:
        return f"{value:.2f}"
