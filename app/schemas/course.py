import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import ApiModel, HexColor, OutModel, Text32, Text120

# Brand colours of SlideShift itself: the recommended start for a new course.
DEFAULT_COURSE_COLORS = ["#0b6e85", "#4f9eaf", "#000000", "#ffffff"]

SlidesLook = Literal["classic", "modern", "minimal"]
LessonTemplate = Literal["classic", "cards", "story"]
PageStyle = Literal["scroll", "slides"]
FigureMode = Literal["keep", "rebuild"]
ChangeLevel = Literal["faithful", "light", "rich"]
Font = Literal["Inter", "Plus Jakarta Sans", "Source Serif 4"]


PictureKind = Literal["photo", "drawing"]


class PictureSettings(ApiModel):
    """AI pictures: photos and drawings from the slides made again by the image model.
    Charts and diagrams are set by the figure mode, never here."""

    mode: Literal["keep", "replace"] = "keep"
    kinds: list[PictureKind] = Field(
        default_factory=lambda: ["photo", "drawing"], min_length=1, max_length=2
    )
    style: Literal["match", "flat", "photo"] = "match"
    # The new pictures wait in the editor, and the page keeps the original until approved.
    approval: bool = True


# The footer of every template slide. The slide number is always on the right; "course" adds
# the course code and the chapter (the project title) on the left. Written by code, never the AI.
SlidesFooter = Literal["number", "course"]


class CourseDefaults(ApiModel):
    """What a new project in this course starts with. Every value is a fixed choice,
    never free text, so nothing here can carry instructions to the model."""

    slides_look: SlidesLook = "classic"
    slides_change_level: ChangeLevel = "light"
    slides_footer: SlidesFooter = "number"
    lesson_template: LessonTemplate = "classic"
    lesson_page_style: PageStyle = "scroll"
    keep_slide_structure: bool = False
    include_quiz: bool = False
    figure_mode: FigureMode = "keep"
    # Figures of an interactive lecture. None (courses saved before it existed) means figure_mode.
    lesson_figure_mode: FigureMode | None = None
    slides_pictures: PictureSettings = Field(default_factory=PictureSettings)
    lesson_pictures: PictureSettings = Field(default_factory=PictureSettings)
    font: Font = "Inter"


class CourseCreate(ApiModel):
    code: Text32
    name: Text120
    term: Text32
    colors: list[HexColor] = Field(
        default_factory=lambda: list(DEFAULT_COURSE_COLORS), min_length=4, max_length=4
    )
    defaults: CourseDefaults = Field(default_factory=CourseDefaults)


class CourseUpdate(ApiModel):
    code: Text32 | None = None
    name: Text120 | None = None
    term: Text32 | None = None
    colors: list[HexColor] | None = Field(default=None, min_length=4, max_length=4)
    defaults: CourseDefaults | None = None


class CourseOut(OutModel):
    id: uuid.UUID
    code: str
    name: str
    term: str
    colors: list[str]
    defaults: CourseDefaults
    project_count: int = 0
    needs_review_count: int = 0
    failed_count: int = 0
    created_at: datetime
    updated_at: datetime


class CourseRef(OutModel):
    id: uuid.UUID
    code: str
