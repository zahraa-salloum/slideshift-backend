"""The new project wizard: what the lecturer picks in steps 3 to 6.

Every choice is a fixed value from a short list, never free text, so nothing the
lecturer types here reaches the model as an instruction. The one exception is the picture
theme of creative slides, which only the image model sees (CreativeSettings). The mapping to
the pipeline's own settings is in app/services/run_settings.py.
"""

import uuid
from typing import Literal

from pydantic import Field, model_validator

from app.models.enums import ProjectMode
from app.schemas.common import ApiModel, HexColor, Text200
from app.schemas.course import (
    CreativeSettings,
    Font,
    LessonTemplate,
    PageStyle,
    PictureSettings,
    SlidesFooter,
    SlidesLook,
)

ChangeLevel = Literal["faithful", "light", "rich"]
FigureMode = Literal["keep", "rebuild"]
ColorSource = Literal["slides", "course", "palette", "custom"]

# Layouts in Slides mode and components in an Interactive lecture, named as in the pipeline.
SlideLayout = Literal["title", "bullets", "steps", "two_column", "table", "callout", "quiz"]
LessonComponent = Literal[
    "text",
    "key_points",
    "reveal",
    "cards",
    "flip_cards",
    "tabs",
    "steps",
    "compare",
    "table",
    "quote",
    "callout",
    "figure",
    "quiz",
]
DiagramKind = Literal["bar_chart", "line_chart", "equation", "flow", "function_plot"]

DEFAULT_LAYOUTS: list[SlideLayout] = ["title", "bullets", "steps", "two_column", "table", "callout"]
DEFAULT_COMPONENTS: list[LessonComponent] = [
    "text",
    "key_points",
    "reveal",
    "cards",
    "flip_cards",
    "tabs",
    "steps",
    "compare",
    "table",
    "quote",
    "callout",
    "figure",
]
DEFAULT_DIAGRAMS: list[DiagramKind] = ["bar_chart", "line_chart", "equation", "flow"]


class LookSettings(ApiModel):
    slides_look: SlidesLook = "classic"
    lesson_template: LessonTemplate = "classic"
    color_source: ColorSource = "slides"
    # main, second, text, background
    colors: list[HexColor] = Field(min_length=4, max_length=4)
    font: Font = "Inter"


class SlidesAiSettings(ApiModel):
    change_level: ChangeLevel = "light"
    layouts: list[SlideLayout] = Field(default_factory=lambda: list(DEFAULT_LAYOUTS), min_length=1)
    figure_mode: FigureMode = "keep"
    pictures: PictureSettings = Field(default_factory=PictureSettings)
    footer: SlidesFooter = "number"


class LessonAiSettings(ApiModel):
    structure: Literal["free", "keep"] = "free"
    # Not used any more: a lecture is always slides (run_settings.build_knobs).
    page_style: PageStyle = "slides"
    components: list[LessonComponent] = Field(
        default_factory=lambda: list(DEFAULT_COMPONENTS), min_length=1
    )
    ai_explanations: bool = False
    figure_mode: FigureMode = "keep"
    diagram_kinds: list[DiagramKind] = Field(default_factory=lambda: list(DEFAULT_DIAGRAMS))
    # What happens to a rebuilt picture whose labels can not be checked against the slide.
    unverified: Literal["keep_original", "show_with_warning"] = "keep_original"
    show_original_button: bool = True
    pictures: PictureSettings = Field(default_factory=PictureSettings)


class CreativeAiSettings(CreativeSettings):
    layouts: list[SlideLayout] = Field(default_factory=lambda: list(DEFAULT_LAYOUTS), min_length=1)
    footer: SlidesFooter = "number"


class ProjectCreate(ApiModel):
    course_id: uuid.UUID
    deck_id: uuid.UUID
    title: Text200
    mode: ProjectMode
    slides: list[int] = Field(min_length=1, max_length=500)
    look: LookSettings
    slides_ai: SlidesAiSettings = Field(default_factory=SlidesAiSettings)
    lesson_ai: LessonAiSettings = Field(default_factory=LessonAiSettings)
    creative_ai: CreativeAiSettings = Field(default_factory=CreativeAiSettings)
    save_as_course_default: bool = False

    @model_validator(mode="after")
    def _unique_slides(self) -> "ProjectCreate":
        if any(n < 1 for n in self.slides):
            raise ValueError("slide numbers start at 1")
        self.slides = sorted(set(self.slides))
        return self


class EstimateRequest(ApiModel):
    mode: ProjectMode
    slide_count: int = Field(ge=1, le=500)
    figure_count: int = Field(default=0, ge=0, le=2000)
    figure_mode: FigureMode = "keep"
    picture_mode: Literal["keep", "replace"] = "keep"
    # Creative slides: the most AI pictures the lecturer allows.
    picture_count: int = Field(default=0, ge=0, le=20)


class EstimateOut(ApiModel):
    calls: int
    slides_per_call: int
    max_repairs_per_call: int
    extra_figure_calls: int
    low_usd: str
    high_usd: str
    # AI pictures: at most one image call per figure (charts and diagrams are skipped), and its cost.
    picture_calls: int = 0
    picture_usd: str = "0.00"
