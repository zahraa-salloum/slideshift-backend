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
    CREATIVE_LAYOUTS,
    DEFAULT_COMPONENTS,
    DEFAULT_DIAGRAMS,
    SLIDES_LAYOUTS,
    CreativeSettings,
    DiagramKind,
    Font,
    LessonComponent,
    LessonTemplate,
    PageStyle,
    PictureSettings,
    SlideLayout,
    SlidesFooter,
    SlidesLogo,
    SlidesLook,
    Unverified,
)
from pipeline.generation_config import GenerationConfig

ChangeLevel = Literal["faithful", "light", "rich"]
FigureMode = Literal["keep", "rebuild"]
ColorSource = Literal["slides", "course", "palette", "custom"]


class LookSettings(ApiModel):
    slides_look: SlidesLook = "classic"
    lesson_template: LessonTemplate = "classic"
    color_source: ColorSource = "slides"
    # main, second, text, background
    colors: list[HexColor] = Field(min_length=4, max_length=4)
    font: Font = "Inter"
    logo_place: SlidesLogo | None = None


class SlidesAiSettings(ApiModel):
    change_level: ChangeLevel = "light"
    layouts: list[SlideLayout] = Field(default_factory=lambda: list(SLIDES_LAYOUTS), min_length=1)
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
    unverified: Unverified = "keep_original"
    show_original_button: bool = True
    pictures: PictureSettings = Field(default_factory=PictureSettings)


class CreativeAiSettings(CreativeSettings):
    layouts: list[SlideLayout] = Field(default_factory=lambda: list(CREATIVE_LAYOUTS), min_length=1)
    footer: SlidesFooter = "number"


class VideoChapter(ApiModel):
    """One chapter as the lecturer left it in the Chapters step: a title and a page range."""

    title: str = Field(default="", max_length=120)
    first: int = Field(ge=1, le=500)
    last: int = Field(ge=1, le=500)


class VideoAiSettings(ApiModel):
    """Video mode. Each chapter is planned as a lecture with lesson_ai, then narrated
    (pipeline/video.py).
    The chapter titles only name the videos: they never reach the model as an instruction."""

    minutes: int = Field(default=6, ge=2, le=15)
    explanations: bool = True
    # Quiz questions from each chapter's lesson pause the video until the student answers.
    questions: bool = True
    animation: Literal["model", "code", "illustrated"] = "model"
    comprehension_seconds: float = Field(default=2.5, ge=0, le=5)
    # The US English Edge voices (pipeline/tts.py): Andrew, Ava and Brian.
    voice: Literal["worker", "edge", "edge_ava", "edge_emma", "edge_brian"] = "worker"
    mp4: bool | None = None
    online_art: bool = False
    # How many beats show a picture, and AI images to fill the gap (pipeline/video_visuals.py).
    visuals: Literal["few", "balanced", "many"] = "balanced"
    # Off by default (row R97): generated pictures do not know the content (a 2-2-1 network was
    # drawn with five inputs) and were up to 87% of a video's cost. Book figures and drawn diagrams
    # come first.
    ai_images: bool = False
    ai_image_limit: int = Field(default=10, ge=0, le=20)
    # One small call rewrites each beat for the ear: v_BE is said "the base to emitter voltage"
    # (R76).
    spoken_words: bool = True
    evidence: bool = True
    chapters: list[VideoChapter] = Field(default_factory=list, max_length=100)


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
    video_ai: VideoAiSettings = Field(default_factory=VideoAiSettings)
    generation_config: GenerationConfig = Field(default_factory=GenerationConfig)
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
    picture_count: int = Field(default=0, ge=0, le=100)  # up to 100


class EstimateOut(ApiModel):
    calls: int
    slides_per_call: int
    max_repairs_per_call: int
    extra_figure_calls: int
    low_usd: str
    high_usd: str
    # AI pictures: at most one image call per figure (charts and diagrams are skipped), and its
    # cost.
    picture_calls: int = 0
    picture_usd: str = "0.00"
