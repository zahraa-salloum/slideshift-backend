"""The editor: a finished run's slides or screens, their checks, edits and changes."""

import uuid
from typing import Literal

from pydantic import Field

from app.models.enums import ProjectMode
from app.schemas.common import ApiModel, OutModel

ItemState = Literal["pass", "review", "fail"]


class CheckOut(OutModel):
    name: str
    label: str
    status: Literal["pass", "warn", "fail", "skipped"]
    summary: str


class EditorItem(OutModel):
    """A slide (Slides mode) or a screen, one section of the page (Interactive lecture)."""

    key: str  # slide number, or the section id such as "s3"
    number: int  # position shown to the lecturer
    title: str
    kind: str  # layout or component
    source_slides: list[int]
    state: ItemState
    reason: str = ""
    deleted: bool = False
    edited: bool = False
    figures: int = 0
    checks: list[CheckOut] = Field(default_factory=list)


class PatchOut(OutModel):
    prompt: str
    target: str
    status: Literal["pass", "fail"]
    checks: list[CheckOut]
    source_slides: list[int]
    has_after: bool


class EditorOut(OutModel):
    project_id: uuid.UUID
    mode: ProjectMode
    run_status: str
    items: list[EditorItem]
    # Interactive lecture: the whole page is checked as one, so its checks are here.
    page_checks: list[CheckOut]
    can_undo: bool
    edit_count: int
    patch: PatchOut | None
    page_token: str


class EditIn(ApiModel):
    action: Literal["delete_slide", "delete_section"]
    slide: int | None = Field(default=None, ge=1, le=500)
    section: str | None = Field(default=None, pattern=r"^s\d{1,3}$")


class PatchIn(ApiModel):
    # What the lecturer asks for. It is sent to the model as a request about this slide only,
    # inside the pipeline's fixed prompt, and the answer is checked like any generated slide.
    prompt: str = Field(min_length=3, max_length=500)
    slide: int | None = Field(default=None, ge=1, le=500)
    section: str | None = Field(default=None, pattern=r"^s\d{1,3}$")


DownloadKind = Literal["pdf", "pptx", "html", "slide_pdf"]
