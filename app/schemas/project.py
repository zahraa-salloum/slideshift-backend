import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.models.enums import ProjectMode, ProjectStatus
from app.schemas.common import ApiModel, OutModel, Text200
from app.schemas.course import CourseRef

ProjectSort = Literal["last_edited", "created", "title"]


class ProjectOut(OutModel):
    id: uuid.UUID
    title: str
    mode: ProjectMode
    status: ProjectStatus
    course: CourseRef
    slide_count: int
    review_count: int
    failed_count: int
    created_at: datetime
    updated_at: datetime
    # Opens the picture of the first slide or screen (GET /projects/{id}/preview?token=). None
    # while the project is still being made; the card then shows its icon.
    preview_token: str | None = None


class ProjectUpdate(ApiModel):
    title: Text200


class StatusCounts(OutModel):
    all: int = 0
    needs_review: int = 0
    processing: int = 0
    ready: int = 0
    failed: int = 0


class ProjectPage(OutModel):
    items: list[ProjectOut]
    total: int
    counts: StatusCounts
    course_count: int


class ProjectQuery(ApiModel):
    course_id: uuid.UUID | None = None
    status: ProjectStatus | None = None
    mode: ProjectMode | None = None
    sort: ProjectSort = "last_edited"
    limit: int = Field(default=12, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=10_000)


class ProjectCreated(OutModel):
    project: ProjectOut
    run_id: uuid.UUID


def with_previews(items: "list[ProjectOut]", token: str) -> "list[ProjectOut]":
    """The projects with the previews token on every one that is not still being made."""
    for item in items:
        if item.status is not ProjectStatus.PROCESSING:
            item.preview_token = token
    return items
