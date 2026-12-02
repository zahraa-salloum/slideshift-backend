import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field

from app.schemas.common import ApiModel, HexColor, OutModel, Text32, Text120

# Brand colours of SlideShift itself: the recommended start for a new course.
DEFAULT_COURSE_COLORS = ["#0b6e85", "#4f9eaf", "#000000", "#ffffff"]


def _template(kind: str):  # type: ignore[no-untyped-def]
    """A template id from the registry (pipeline/templates.py). A name from before the registry
    (modern, minimal, cards, story) reads as the default, so saved courses and drafts still load.
    Anything else is refused: it is a fixed choice, never free text that could reach a model."""

    def check(value: object) -> str:
        from pipeline import templates

        if not isinstance(value, str):
            raise ValueError("Choose a template.")
        if value in templates.LEGACY:
            return str(templates.DEFAULT)
        if not templates.known(kind, value):
            raise ValueError("This template does not exist.")
        return value

    return check


SlidesLook = Annotated[str, BeforeValidator(_template("slides"))]
LessonTemplate = Annotated[str, BeforeValidator(_template("lesson"))]
PageStyle = Literal["scroll", "slides"]
FigureMode = Literal["keep", "rebuild"]
ChangeLevel = Literal["faithful", "light", "rich"]
Font = Literal[
    "Inter",
    "Plus Jakarta Sans",
    "Source Serif 4",
    "Atkinson Hyperlegible",
    "Source Sans 3",
    "Lexend",
    "Merriweather",
    "Nunito",
    "IBM Plex Sans",
    "Calibri",
    "Arial",
    "Aptos",
    "Times New Roman",
    "Cambria",
    "Georgia",
    "Verdana",
    "Tahoma",
    "Trebuchet MS",
]


PictureKind = Literal["photo", "drawing"]


class PictureSettings(ApiModel):
    """AI pictures: photos and drawings from the slides made again by the image model.
    Charts and diagrams are set by the figure mode, never here."""

    mode: Literal["keep", "replace"] = "keep"
    kinds: list[PictureKind] = Field(
        default_factory=lambda: list[PictureKind](["photo", "drawing"]), min_length=1, max_length=2
    )
    style: Literal["match", "flat", "photo"] = "match"
    # The new pictures wait in the editor, and the page keeps the original until approved.
    approval: bool = True
    # Each new picture is asked for on white, and its background is removed (the picture as made is
    # kept, so the editor can restore it).
    remove_background: bool = False


# The footer of every template slide. The slide number is always on the right; "course" adds
# the course code and the chapter (the project title) on the left. Written by code, never the AI.
SlidesFooter = Literal["number", "course"]
# Where code draws the course logo on template slides (pipeline/logo.py). A lesson shows it
# above its title whenever the course has one.
SlidesLogo = Literal["cover_footer", "cover_top_right", "top_right", "cover", "footer", "none"]


# Layouts in Slides mode and components in an Interactive lecture, named as in the pipeline.
SlideLayout = Literal[
    "title",
    "bullets",
    "steps",
    "two_column",
    "table",
    "callout",
    "quiz",
    "cards",
    "key_point",
    # Diagram layouts, like SmartArt (pipeline/smart.py).
    "process",
    "cycle",
    "hub",
    "pyramid",
    "timeline",
    "matrix",
    "blocks",
    "hexagons",
]
DIAGRAM_LAYOUTS: list[SlideLayout] = [
    "process",
    "cycle",
    "hub",
    "pyramid",
    "timeline",
    "matrix",
    "blocks",
    "hexagons",
]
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
DiagramKind = Literal["bar_chart", "line_chart", "equation", "flow", "function_plot", "code"]

DEFAULT_LAYOUTS: list[SlideLayout] = ["title", "bullets", "steps", "two_column", "table", "callout"]
# Slides and PDF to slides draw points as diagrams when they fit one (28 November 2026): the new
# default.
SLIDES_LAYOUTS: list[SlideLayout] = [*DEFAULT_LAYOUTS, "cards", *DIAGRAM_LAYOUTS]
# Creative slides make a new, designed deck: cards and key point too (row 251).
CREATIVE_LAYOUTS: list[SlideLayout] = [*DEFAULT_LAYOUTS, "cards", "key_point", *DIAGRAM_LAYOUTS]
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
# Code from a screenshot (row 264) is on by default: it is checked by OCR, not only by the lecturer.
DEFAULT_DIAGRAMS: list[DiagramKind] = ["bar_chart", "line_chart", "equation", "flow", "code"]
Unverified = Literal["keep_original", "show_with_warning"]

CreativeTheme = Literal["match", "photo", "flat", "watercolour", "line"]


def _theme_text(value: object) -> str:
    from pipeline.images import clean_theme_text

    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("Describe the theme in words.")
    return str(clean_theme_text(value))


def _style_guide(value: object) -> str:
    from pipeline.deck_style import clean_style_guide

    if value is None:
        return ""
    if not isinstance(value, str):
        return ""
    return str(clean_style_guide(value))


class CreativeSettings(ApiModel):
    """Creative slides: new slides written from the text of the deck, with AI pictures.

    theme_text is the one thing a lecturer types that reaches a model. It goes only to the image
    model, which can only answer with a picture (pipeline/images.py checks that), never to the
    model that writes the slides, and it is cleaned to one short line first."""

    # "most": every line of the deck is placed. "main": details may be left out (listed in the
    # editor).
    text: Literal["most", "main"] = "most"
    # None: the AI decides, about one slide per idea.
    slide_count: int | None = Field(default=None, ge=3, le=200)
    # The most AI pictures the AI may add. 0: none.
    pictures: int = Field(default=8, ge=0, le=100)  # up to 100
    theme: CreativeTheme = "match"
    theme_text: Annotated[str, BeforeValidator(_theme_text)] = ""
    # The new pictures wait in the editor, and the slide has no picture until approved.
    approval: bool = True
    # As PictureSettings.remove_background.
    remove_background: bool = False
    # The deck's own photos, charts and diagrams: kept with their text, or left out.
    own_pictures: Literal["keep", "drop"] = "drop"  # always left out


class CourseDefaults(ApiModel):
    """What a new project in this course starts with. Every value is a fixed choice, never free
    text, so nothing here can carry instructions to the model. The one exception is the creative
    picture theme in words, which only the image model sees (CreativeSettings)."""

    slides_look: SlidesLook = "classic"
    slides_change_level: ChangeLevel = "light"
    slides_footer: SlidesFooter = "number"
    slides_logo: SlidesLogo = "cover_footer"
    lesson_template: LessonTemplate = "classic"
    # Not used any more: a lecture is always slides. Kept so saved courses still read.
    lesson_page_style: PageStyle = "slides"
    keep_slide_structure: bool = False
    # Not used any more: the course setting "Let the AI add quiz questions" was removed, and a quiz
    # is the Quiz layout ticked in the wizard. Kept so saved courses still read.
    include_quiz: bool = False
    figure_mode: FigureMode = "keep"
    # Figures of an interactive lecture. None (courses saved before it existed) means figure_mode.
    lesson_figure_mode: FigureMode | None = None
    slides_pictures: PictureSettings = Field(default_factory=PictureSettings)
    lesson_pictures: PictureSettings = Field(default_factory=PictureSettings)
    creative: CreativeSettings = Field(default_factory=CreativeSettings)
    font: Font = "Inter"
    # Optional concise writing & formatting guide extracted by the LLM from a lecturer's reference
    # deck.
    style_guide: Annotated[str, BeforeValidator(_style_guide)] = ""
    # The rest of what each wizard asks, so a course can set every choice of its three modes and a
    # new project starts from them (row 217). Courses saved before have the wizard's defaults.
    slides_layouts: list[SlideLayout] = Field(
        default_factory=lambda: list(SLIDES_LAYOUTS), min_length=1
    )
    lesson_components: list[LessonComponent] = Field(
        default_factory=lambda: list(DEFAULT_COMPONENTS), min_length=1
    )
    # A closing "Thank you" slide (slides, creative slides) or screen (lecture), drawn by code
    # (row 222).
    thank_you_slide: bool = False
    lesson_ai_explanations: bool = False
    lesson_diagram_kinds: list[DiagramKind] = Field(default_factory=lambda: list(DEFAULT_DIAGRAMS))
    lesson_unverified: Unverified = "keep_original"
    lesson_show_original: bool = True
    creative_layouts: list[SlideLayout] = Field(
        default_factory=lambda: list(CREATIVE_LAYOUTS), min_length=1
    )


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


class CourseLogo(ApiModel):
    """The course logo as stored (services/course_logo.py). Its picture: GET /courses/{id}/logo."""

    width: int = Field(ge=1)
    height: int = Field(ge=1)
    background_removed: bool = False
    # Goes up with every change, so the page asks for the new picture.
    version: int = Field(default=1, ge=1)
    # A second logo for dark covers (GET /courses/{id}/logo/cover), set by "Match a previous deck".
    has_cover: bool = False


class LogoBackgroundIn(ApiModel):
    remove: bool


class CourseOut(OutModel):
    id: uuid.UUID
    code: str
    name: str
    term: str
    colors: list[str]
    defaults: CourseDefaults
    logo: CourseLogo | None = None
    project_count: int = 0
    needs_review_count: int = 0
    failed_count: int = 0
    created_at: datetime
    updated_at: datetime


class CourseRef(OutModel):
    id: uuid.UUID
    code: str
