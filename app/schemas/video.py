"""Video mode: the chapters of a book or deck, and the video made for each (app/services/video_service.py)."""

import uuid
from typing import Literal

from app.schemas.common import OutModel
from pipeline.video_scene_edit import VisualEdit


class DetectedChapter(OutModel):
    number: int
    title: str
    first: int
    last: int
    minutes: float = 0          # estimated from the chapter's words; at most MAX_MINUTES unless one page is longer
    split: bool = False         # a longer chapter split into parts so each video can teach it well


class ChaptersOut(OutModel):
    """The chapters found by code, for the wizard: from the PDF's bookmarks, its chapter titles, or
    blocks of pages when the book has neither."""

    chapters: list[DetectedChapter]
    found_by: Literal["bookmarks", "titles", "blocks"]
    max_minutes: int = 10       # the longest video (pipeline.chapters.MAX_MINUTES)
    max_videos: int = 30        # more chapters than this and the document is too long for one project


class VideoCheck(OutModel):
    name: str
    label: str
    status: str
    summary: str
    findings: list[str]


class VideoAiText(OutModel):
    """An explanation the model wrote in its own words, shown in the video as AI added."""

    id: str
    beat: int
    text: str
    approved: bool


class VideoScene(OutModel):
    title: str
    objective: str
    visual_purpose: str
    transition: Literal["cut", "continue", "compare"]
    claim_ids: list[str]


class VideoBeat(OutModel):
    section: int
    say: str
    explain: str
    seconds: float | None = None
    scene: VideoScene | None = None
    visual_edit: VisualEdit | None = None


class VideoChapterOut(OutModel):
    number: int
    title: str
    first: int
    last: int
    state: Literal["waiting", "working", "pass", "review", "fail"]
    note: str
    seconds: float | None
    has_mp4: bool
    has_player: bool
    checks: list[VideoCheck]
    ai_texts: list[VideoAiText]
    script: list[VideoBeat]


class VideoOut(OutModel):
    project_id: uuid.UUID
    title: str
    chapters: list[VideoChapterOut]
    # For the <video> and player addresses, which can not send the bearer token.
    page_token: str
