"""The editor: a finished run's slides or screens, their checks, edits and changes."""

import uuid
from typing import Annotated, Literal

from pydantic import Field, model_validator

from app.models.enums import ProjectMode
from app.schemas.common import ApiModel, OutModel

ItemState = Literal["pass", "review", "fail"]


class CheckOut(OutModel):
    name: str
    label: str
    status: Literal["pass", "warn", "fail", "skipped"]
    summary: str
    # The lecturer pressed Accept anyway (row 261): the status stays what the check found, but it
    # no longer fails the slide or holds it for review.
    accepted: bool = False


class AcceptCheckIn(ApiModel):
    """Accept what a check found on one slide or screen ("page": the whole lecture), or take it
    back."""

    item: str = Field(pattern=r"^(page|title|thank-you|\d{1,4}|s\d{1,4})$")
    check: str = Field(pattern=r"^[a-z_]{1,40}$")
    accept: bool = True


# waiting: AI pictures made by the run wait for the lecturer, and the page still shows the original.
FigureStatus = Literal[
    "picture", "verified", "unverified", "checked", "edited", "ai_image", "waiting", "fallback"
]


class FigureVersion(OutModel):
    key: str  # "original", "diagram" or "image:<name>"
    label: str
    on_page: bool
    # Cut from the slide by the lecturer (row 347): their own picture, not an AI picture.
    cut: bool = False
    # A looping GIF made by code from one picture of the figure (Animate).
    animated: bool = False
    # Explain with an animation: a new explanation of the slide, planned by the model, drawn by
    # code.
    explained: bool = False


class ChartSeries(OutModel):
    name: str
    values: list[float | None]


class ChartData(OutModel):
    kind: str
    categories: list[str]
    series: list[ChartSeries]


class FigureOut(OutModel):
    id: str
    slide: int
    source_slide: int | None = None
    kind: str  # "picture", "photo" or "drawing", or the rebuilt kind such as bar_chart or flow
    status: FigureStatus
    versions: list[FigureVersion]
    can_new_picture: bool
    # Cut from the slide (row 347): a figure of an original slide, not a creative or added place.
    can_cut: bool = False
    # Animate: a looping GIF made by code from the original or a new picture. Not for a diagram.
    can_animate: bool = False
    can_redraw: bool = False
    redraw_note: str = ""
    chart: ChartData | None = None
    # The rebuilt diagram is too tall for a page that can not scroll (a template slide, a lecture
    # as slides), so the page shows the original picture and the diagram can not be chosen.
    too_tall: bool = False
    # The prompt a new picture starts from: what the AI pictures step would send now, else the
    # prompt of the figure's last new picture. Empty when none was made.
    prompt: str = ""
    # The course colours in words ("teal and blue"), for the "Slide colours" style of a new picture.
    # Never a colour code: the image model writes a code into the picture as text.
    colors: str = ""
    # The crop kept of each picture of the figure, by version key ("original" or "image:<name>"), as
    # [left, top, right, bottom] shares of that picture. A picture with no entry is not cropped.
    crops: dict[str, list[float]] = Field(default_factory=dict)
    # The versions whose flat background is removed (shown transparent on the page).
    backgrounds: list[str] = Field(default_factory=list)
    # Creative slides: the place for an AI picture on a new slide. Its "original" is no picture.
    slot: bool = False
    # The lecturer's size and place (row 248): large and auto unless they chose others.
    size: Literal["small", "medium", "large"] = "large"
    place: Literal["auto", "right", "left", "below"] = "auto"
    # Where the picture is on its slide now, as built: what Auto chose. Empty when not on a slide
    # page.
    shown_place: Literal["", "right", "left", "below"] = ""


class SourceLine(OutModel):
    """Creative slides: a line of an old slide this new slide was written from, and where it is
    now."""

    id: str  # "13.2": the second line of old slide 13
    slide: int  # the old slide
    text: str
    where: int | None  # the new slide it is on, None when it is on no slide
    open: bool = False  # on no slide, and the lecturer has not decided about it yet


class LeftOutLine(OutModel):
    id: str
    slide: int
    text: str
    suggested: int | None  # the new slide it fits best: the one with most lines of its old slide


class SlideMove(OutModel):
    slide: int  # an old slide
    to: list[int]  # the new slides its lines are on


class CreativeOut(OutModel):
    """Creative slides, for the whole deck: how much of the text is on the new slides, the lines on
    no slide, where each old slide went, and the AI pictures."""

    lines: int
    kept: int
    left_out: list[LeftOutLine]
    moves: list[SlideMove]
    pictures_allowed: int
    pictures_made: int
    theme: str
    theme_text: str
    plan_fallback: bool = False


class PictureDraftOut(OutModel):
    """Write it for me: a first prompt for a new picture, for the lecturer to edit."""

    prompt: str
    labels: list[str]
    # True when the labels were checked against the text printed in the figure on the slide.
    from_slide: bool


class AiTextOut(OutModel):
    """Text the model wrote itself (a heading, a card title, a note or a quiz question)."""

    id: str
    kind: Literal["heading", "label", "ai", "question"]
    text: str
    item_key: str | None
    approved: bool
    # A quiz question taken from the slides as it is: it has a card to be removed, nothing to
    # approve
    from_slides: bool = False


class TextField(OutModel):
    """One piece of text on a slide or screen that the lecturer can change (Edit text)."""

    path: str  # where it is in the slide or section, such as "items.1.text"
    label: str  # "Step 2", "Row 3, column 2"
    value: str
    was: str | None = None  # the text before the lecturer first changed it
    added: bool = False  # the paragraph the lecturer added with Add text (one per slide or screen)


class EditorItem(OutModel):
    """A slide (Slides mode) or a screen, one section of the page (Interactive lecture)."""

    key: str  # slide number, or the section id such as "s3"
    number: int  # position shown to the lecturer; for a lecture as slides, its first screen
    # Lecture as slides: every screen the section is shown on, as the student counts them.
    # A long table or quiz takes several; a section without a heading shares the one above.
    screens: list[int] = Field(default_factory=list)
    title: str
    kind: str  # layout or component
    source_slides: list[int]
    state: ItemState
    reason: str = ""
    deleted: bool = False
    edited: bool = False
    figures: int = 0
    figure_ids: list[str] = Field(default_factory=list)
    unapproved_ai_text: int = 0
    checks: list[CheckOut] = Field(default_factory=list)
    # Edit text: every text of the slide or screen, in reading order.
    texts: list[TextField] = Field(default_factory=list)
    # A picture of the new slide exists (Slides mode). Changes when the slide is edited, so
    # the list asks for the new picture; empty when there is none (a failed slide).
    picture: str = ""
    # Creative slides: the lines of the old slides this new slide was written from.
    sources: list[SourceLine] = Field(default_factory=list)


class PatchOut(OutModel):
    prompt: str
    target: str
    status: Literal["pass", "fail"]
    checks: list[CheckOut]
    source_slides: list[int]
    has_after: bool


class SlideLookSuggestion(OutModel):
    template_id: str
    template_name: str
    font: str
    colors: list[str]
    reason: str


class EditorOut(OutModel):
    project_id: uuid.UUID
    mode: ProjectMode
    run_status: str
    items: list[EditorItem]
    # Slides, or the screens a student moves through (the title screen and split parts included).
    screen_count: int = 0
    # Interactive lecture: the whole page is checked as one, so its checks are here.
    page_checks: list[CheckOut]
    can_undo: bool
    edit_count: int
    patch: PatchOut | None
    figures: list[FigureOut] = Field(default_factory=list)
    ai_texts: list[AiTextOut] = Field(default_factory=list)
    # A lecture's title screen: its title and subtitle, edited as the section "title" (row 276).
    title_texts: list[TextField] = Field(default_factory=list)
    page_token: str
    creative: CreativeOut | None = None
    suggested_look: SlideLookSuggestion | None = None
    # Slides of a course that ends its decks with a Thank you: drawn by code after the last slide,
    # in the preview and the downloads (page "thank-you", row 222).
    thank_you: bool = False


class LineIn(ApiModel):
    """Creative slides: add a line on no slide to a new slide, or leave it out on purpose."""

    action: Literal["add_line", "leave_line"]
    line: str = Field(pattern=r"^\d{1,4}\.\d{1,4}$")
    slide: int | None = Field(default=None, ge=1, le=500)


class EditIn(ApiModel):
    action: Literal["delete_slide", "delete_section", "delete_question"]
    slide: int | None = Field(default=None, ge=1, le=500)
    section: str | None = Field(default=None, pattern=r"^s\d{1,3}$")
    # delete_question: the text of the quiz question to take out of a lecture (row 278)
    question: str | None = Field(default=None, max_length=600)


class TextIn(ApiModel):
    """New words for some fields of one slide (Slides) or one screen (Interactive lecture).
    Only the words change, and the page is built and checked again with no model call."""

    slide: int | None = Field(default=None, ge=1, le=500)
    section: str | None = Field(default=None, pattern=r"^s\d{1,3}$")
    fields: dict[str, Annotated[str, Field(max_length=600)]] = Field(min_length=1, max_length=80)
    # The text each changed field showed when the editor opened it. A field changed since (in
    # another tab) is not saved over (row 364). Optional: an editor from before sends none.
    was: dict[str, Annotated[str, Field(max_length=4000)]] | None = Field(
        default=None, max_length=80
    )


class TextFitOut(OutModel):
    """Would the page still fit with the new words? Nothing is saved."""

    fits: bool
    shrunk: bool
    summary: str


class PatchIn(ApiModel):
    # What the lecturer asks for. It is sent to the model as a request about this slide only,
    # inside the pipeline's fixed prompt, and the answer is checked like any generated slide.
    prompt: str = Field(min_length=3, max_length=500)
    slide: int | None = Field(default=None, ge=1, le=500)
    section: str | None = Field(default=None, pattern=r"^s\d{1,3}$")


DownloadKind = Literal["pdf", "pptx", "pptx_template", "html", "slide_pdf"]


class FigureChoiceIn(ApiModel):
    # none: no picture, the figure is left off the slide or screen (row 228).
    version: Literal["original", "diagram", "image", "none"]
    image: str | None = Field(default=None, pattern=r"^[A-Za-z0-9]{1,20}_[a-f0-9]{8}\.(png|gif)$")


class FigureNumbersIn(ApiModel):
    # One list per series, one value per category. Empty means a gap in the chart.
    values: list[list[float | None]] = Field(min_length=1, max_length=6)


CROP_VERSION = r"^(original|image:[A-Za-z0-9]{1,20}_[a-f0-9]{8}\.png)$"


class FigureCropIn(ApiModel):
    """Keep a part of one picture of a figure. The whole picture, [0, 0, 1, 1], undoes a crop."""

    version: str = Field(pattern=CROP_VERSION)
    box: list[float] = Field(min_length=4, max_length=4)


class FigureCutIn(ApiModel):
    """Cut the figure again from its original slide: [left, top, right, bottom] shares of the
    slide."""

    box: list[float] = Field(min_length=4, max_length=4)


class FigureBackgroundIn(ApiModel):
    """Remove the flat background of one picture of a figure, or put it back."""

    version: str = Field(pattern=CROP_VERSION)
    remove: bool


class FigureLookIn(ApiModel):
    """The size of a picture on the page, or where the slide's pictures go (row 248). One of
    them."""

    size: Literal["small", "medium", "large"] | None = None
    place: Literal["auto", "right", "left", "below"] | None = None

    @model_validator(mode="after")
    def _one(self) -> "FigureLookIn":
        if (self.size is None) == (self.place is None):
            raise ValueError("Give the size or the place.")
        return self


class FigureAnimateIn(ApiModel):
    """Animate one picture of a figure: the original or one new picture (not an animation)."""

    version: str = Field(default="original", pattern=CROP_VERSION)


class FigurePictureIn(ApiModel):
    # Empty asks again with the prompt of the figure's last new picture ("Try again").
    prompt: str = Field(default="", max_length=1000)
    # A new picture place on a lecture belongs to one screen (row 248). Empty on slides.
    section: str = Field(default="", pattern=r"^(s\d{1,4})?$")
