"""Templates: the looks of slides and of interactive lectures (pipeline/templates.py)."""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.schemas.common import ApiModel, HexColor, OutModel

TemplateKind = Literal["slides", "lesson"]


class TemplateOut(OutModel):
    id: str
    kind: TemplateKind
    name: str
    description: str
    # The lecturer's courses that start new projects with this template, by course code.
    default_in: list[str]
    # The lecturer marked it with the heart (row 230).
    favorite: bool = False
    # The palette its card shows, saved by the admin (row 232). None: SlideShift's colours.
    colors: list[str] | None = None


class ExamplePage(OutModel):
    """One example slide (a layout) or the whole example lecture, as a self contained page."""

    key: str
    label: str
    html: str


class TemplateExampleOut(OutModel):
    template: TemplateOut
    pages: list[ExamplePage]


# ------------------------------------------------------------------ admin templates

TemplateKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]
TemplateCss = Annotated[str, StringConstraints(max_length=40_000)]


CardColors = Annotated[list[HexColor], Field(min_length=4, max_length=4)]


class AdminTemplateIn(ApiModel):
    kind: TemplateKind
    key: TemplateKey
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)] = ""
    css: TemplateCss = ""
    # main, second, text, background: the card in the template lists shows these (row 232).
    colors: CardColors | None = None


class AdminTemplateUpdate(ApiModel):
    """Only the fields sent change. The key and kind are fixed once made: projects store the key."""

    name: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] | None
    ) = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)] | None = (
        None
    )
    css: TemplateCss | None = None
    # Sent as null, the card goes back to SlideShift's colours; not sent, it stays as it is.
    colors: CardColors | None = None


class TemplateCheck(OutModel):
    passed: bool
    problems: list[str]
    pages: int
    # True when this check is of the CSS saved now; an edit since makes it out of date.
    current: bool


class AdminTemplateOut(OutModel):
    id: str  # the record id; built in templates use their key
    kind: TemplateKind
    key: str
    name: str
    description: str
    css: str
    built_in: bool
    published: bool
    # The draft differs from what lecturers get now.
    changed_since_publish: bool
    check: TemplateCheck | None
    default_in: list[str]
    colors: list[str] | None = None


class AdminPreviewIn(ApiModel):
    kind: TemplateKind
    css: TemplateCss
    colors: list[HexColor] | None = None


class GenerateIn(ApiModel):
    """Generate a template. With no idea the model writes one first."""

    kind: TemplateKind
    idea: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1200)] = ""
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""


class GeneratedTemplate(OutModel):
    """A draft written by the model, not saved: the editor shows it to be looked at and saved."""

    kind: TemplateKind
    name: str
    key: str
    idea: str
    description: str
    css: str
    # The full check of this CSS, run while it was made. Save and check again to publish.
    check: TemplateCheck | None
    calls: int
