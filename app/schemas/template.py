"""Templates: the looks of slides and of interactive lectures (pipeline/templates.py)."""

from typing import Literal

from app.schemas.common import OutModel

TemplateKind = Literal["slides", "lesson"]


class TemplateOut(OutModel):
    id: str
    kind: TemplateKind
    name: str
    description: str
    # The lecturer's courses that start new projects with this template, by course code.
    default_in: list[str]


class ExamplePage(OutModel):
    """One example slide (a layout) or the whole example lecture, as a self contained page."""

    key: str
    label: str
    html: str


class TemplateExampleOut(OutModel):
    template: TemplateOut
    pages: list[ExamplePage]
