"""Data shapes shared by the whole lab.

SlideIR   what we extract from the original deck (the source of truth).
SlideSpec what the model returns in template mode.
Theme     the locked colors. Generated slides may use nothing else.
"""
from __future__ import annotations

import re
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


class Theme(BaseModel):
    primary: str = "#12355B"
    accent: str = "#F2A541"
    background: str = "#FFFFFF"
    text: str = "#1A1A1A"

    @field_validator("primary", "accent", "background", "text")
    @classmethod
    def _hex(cls, value: str) -> str:
        value = value.strip()
        if not HEX_COLOR.match(value):
            raise ValueError("theme colors must look like #A1B2C3")
        return value.upper()

    def colors(self) -> dict[str, str]:
        return {"primary": self.primary, "accent": self.accent,
                "background": self.background, "text": self.text}


class Paragraph(BaseModel):
    """One paragraph of the source slide, with wrapped lines joined and the bullet mark removed."""
    text: str
    level: int = 0
    bullet: bool = False


class SlideElement(BaseModel):
    id: str
    kind: Literal["title", "text", "table", "notes"]
    text: str
    # Empty for tables and for decks uploaded before the structure was recorded.
    paragraphs: list[Paragraph] = Field(default_factory=list)
    # Read from a picture (ocr.py), not from the deck's text.
    from_picture: bool = False
    # The text of this picture (a figure id) on a slide with text of its own: the slide shows the
    # picture or this text, so the text is needed only when the picture is not on the page.
    figure: str = ""
    # Where a loose text box of a PPTX sits, as shares of the slide (left, top, right, bottom). A text
    # box PowerPoint draws as shapes in the PDF (rotated, row 207) is found in a diagram by it.
    place: list[float] | None = None


class Figure(BaseModel):
    """A picture, chart or diagram cropped from the slide (see figures.py)."""
    id: str
    file: str
    width: int
    height: int
    # Where it sits on the PDF page, in points. Empty for decks uploaded before it was saved.
    box: list[float] = Field(default_factory=list)
    # A diagram drawn with shapes (figures.drawn_areas), not a picture. Its labels are the slide texts
    # inside it: they are part of the figure, so they are not slide text the model must write again.
    drawn: bool = False
    labels: list[str] = Field(default_factory=list)
    vision_kind: str = ""
    vision_name: str = ""
    vision_caption: str = ""
    vision_place: str = ""
    # The scanned page itself: a picture over most of a slide with no text. The AI reads its text from
    # the slide picture, so showing it too repeats the text, and it is optional (row 177).
    scan: bool = False
    # A picture on the deck's cover (its first slide): the logo, or the title drawn as a picture. The
    # title layout shows no figures, so they are optional; required, they pushed the cover into a
    # figure layout with cut pieces of the title ("G415", "ion Net", row 182).
    cover: bool = False
    # A copy of the course logo (logo.py). The template places the logo itself, so it is not offered to
    # the model and is optional. Set for a run from run["logo_figures"], never stored in deck.json.
    logo: bool = False
    # Creative slides (creative.py): the place for an AI picture on a new slide. It has no picture of
    # its own (its file does not exist), so it is on the page only once an AI picture is chosen for it.
    # Code places it, so it is not offered to the model and the figures check does not ask for it.
    slot: bool = False
    # The words read (OCR) in a generated presentation visual, lower case: when they hold the words the slide
    # would show, the slide shows only its title and the picture (visual_progress.picture_only).
    picture_words: list[str] = Field(default_factory=list)
    # The slide's own sentence that a new picture explains, shown under it (visual_progress.explain_pictures).
    explain: str = ""


class SlideIR(BaseModel):
    number: int
    title: str = ""
    worked_stage: Literal["", "problem", "derivation", "substitution", "result"] = ""
    # A page that is only a picture of the slide (scanned.py, row 315), and the version of scanned.py that
    # read its text and figures from that picture (0: not read yet; read at the first run of the deck).
    picture_page: bool = False
    picture_read: int = 0
    # A slide with nothing on it: no text, no figure, and its picture one colour (row 362). Its checks
    # say it is blank, not "a picture or a scanned page"; anything written on it is made up.
    blank: bool = False
    # The version of ocr.py that read the pictures of text on the slide, at upload or, past the upload's
    # time budget, at the first run (row 320); 0: not read yet. A reading older than the code is read
    # again at the next run, so a better reader reaches the decks read before it (row 321). Decks saved
    # with true load as version 1.
    pictures_read: int = 0
    elements: list[SlideElement] = Field(default_factory=list)
    notes: str = ""
    image: Optional[str] = None
    pictures: int = 0
    # Empty for decks uploaded before figures were cropped.
    figures: list[Figure] = Field(default_factory=list)
    # Lines and shapes drawn on the slide, such as a diagram or a table drawn with lines (figures.count_shapes).
    shapes: int = 0
    # Of those, the ones outside every figure: a drawn diagram that could not be cut out. None for
    # decks uploaded before it was counted.
    loose_shapes: Optional[int] = None

    def source_texts(self, include_notes: bool, shown: set[str] | frozenset[str] = frozenset()) -> list[str]:
        """The slide's text. The text of a picture (SlideElement.figure) is left out when that picture
        is in `shown`: the page shows it as the picture instead (ocr.py)."""
        texts: list[str] = []
        for element in self.elements:
            if element.kind == "notes" or (element.figure and element.figure in shown):
                continue
            if element.paragraphs:
                texts += [paragraph.text for paragraph in element.paragraphs]
            elif element.kind == "table":
                texts += [row for row in element.text.splitlines() if row.strip()]   # a lost row is named
            else:
                texts.append(element.text)
        if include_notes and self.notes:
            texts.append(self.notes)
        return join_raised_lines([mend_broken_words(text) for text in texts if text.strip()])

    def outline(self) -> list[dict] | None:
        """Body paragraphs as {"text", "sub", "bullet"} dicts. None when the deck has no structure recorded."""
        return outline_of([element.model_dump() for element in self.elements])


MAX_CARDS = 6        # a grid of more cards no longer fits a slide with room to read

# Layouts with no room for a figure: a cover and a quiz (render._body).
NO_FIGURE_LAYOUTS = ("title", "quiz")


# A word a PDF broke at the end of a line: "par- ticular", "consid- ering" (row 237). Not "high- and low-level".
_BROKEN_WORD = re.compile(r"\b([A-Za-z]{2,})- ([a-z]{2,})\b")
_APART = {"and", "or", "nor", "to", "than"}


_RAISED_START = "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ"
_RAISED_BREAK = re.compile(r"\s*\n\s*(?=[" + _RAISED_START + r"])")
_RAISED_WORD = re.compile(r"^([" + _RAISED_START + r"]+)(?=[A-Za-z])")


def join_raised_lines(texts: list[str]) -> list[str]:
    """A line that starts with superscript characters is the power of the line above, put on a line of its own
    by the PDF ("y_A=3", then "⁹⁷mod 353 = 40"): it is joined back, so the slide's 3 to the 97 is not counted
    lost against two broken lines (evaluation D1 slides 19, 20, 47, 48, every repeat, 2 December 2026)."""
    joined: list[str] = []
    for text in texts:
        text = _RAISED_BREAK.sub("", text)
        if joined and text.lstrip()[:1] in _RAISED_START and text.strip():
            # "⁹⁷mod" has no space: the power ends where the word begins ("3⁹⁷ mod 353").
            raised = _RAISED_WORD.sub(r"\1 ", text.lstrip())
            joined[-1] = joined[-1].rstrip() + raised
        else:
            joined.append(text)
    return joined


def mend_broken_words(text: str) -> str:
    """The slide text with words broken over two lines joined again, so the text checks do not count
    the model's "particular" as a lost "par- ticular"."""
    return _BROKEN_WORD.sub(
        lambda m: m.group(0) if m.group(2) in _APART else m.group(1) + m.group(2), text)


def outline_of(elements: list[dict]) -> list[dict] | None:
    """Fold paragraph levels into main points and sub-points (the templates nest one level)."""
    outline: list[dict] = []
    # A deck uploaded before bullet levels were recorded has body text with no paragraphs. A slide
    # with only a title and a table has no body text at all, and its outline is empty, not unknown
    # (run 0babba94edc4, slide 24, row 245).
    known = not any(element.get("kind") == "text" and str(element.get("text") or "").strip()
                    and not element.get("paragraphs") and not element.get("from_picture")
                    for element in elements)
    for element in elements:
        # Text read from a picture has no reliable bullet levels, so "Structure kept" does not judge it.
        if element.get("kind") in ("title", "notes") or element.get("from_picture"):
            continue
        parent = None
        paragraphs = element.get("paragraphs") or []
        for paragraph, level in zip(paragraphs, _levels(paragraphs)):
            sub = bool(level > 0 and parent is not None)
            outline.append({"text": paragraph["text"], "sub": sub, "bullet": bool(paragraph.get("bullet"))})
            if not sub:
                parent = paragraph
    return outline if known else None


def _levels(paragraphs: list[dict]) -> list[int]:
    """The level of each paragraph as the templates nest it. A plain line at the top level that heads
    three levels (the line, bullets, and sub-bullets under them) counts as a heading: the bullets
    under it are main points and their sub-bullets the sub-points. Folded as they were, the bullets
    became sub-points of the line and their own sub-bullets were lost, and a reply that kept the
    three levels failed "Structure kept" (CENG415 ch1 slide 30, row 176). A plain line with only one
    level of bullets under it keeps them as its sub-points."""
    levels = [int(paragraph.get("level", 0)) for paragraph in paragraphs]
    shifted = list(levels)
    start = 0
    while start < len(paragraphs):
        end = start + 1
        while end < len(paragraphs) and levels[end] > 0:
            end += 1
        heading = levels[start] == 0 and not paragraphs[start].get("bullet")
        if heading and any(level >= 2 for level in levels[start + 1:end]):
            shifted[start + 1:end] = [max(0, level - 1) for level in levels[start + 1:end]]
        start = end
    return shifted


class Deck(BaseModel):
    id: str
    name: str
    kind: Literal["pdf", "pptx"]
    slides: list[SlideIR]
    suggested_theme: Theme = Field(default_factory=Theme)
    theme_source: str = ""
    warnings: list[str] = Field(default_factory=list)
    # Seconds spent reading the deck, by step. Empty for decks uploaded before this was recorded.
    timings: dict[str, float] = Field(default_factory=dict)


def _plain(value: object) -> object:
    """Models sometimes write {"text": "..."} where a plain string is expected."""
    return value.get("text", "") if isinstance(value, dict) else value


class Item(BaseModel):
    """A list item. `sub` holds the sub-bullets shown under it. `bullet` false shows it as plain text."""
    text: str = ""
    sub: list[str] = Field(default_factory=list)
    bullet: bool = True
    # A Tabler icon name for the point in a diagram layout or a card (smart.py). Code checks it exists and
    # draws it; an unknown name is replaced by the best match for the point's words, or no icon.
    icon: str = ""

    model_config = {"extra": "ignore"}

    @field_validator("sub", mode="before")
    @classmethod
    def _sub(cls, value: object) -> object:
        """A sub-bullet with sub-bullets of its own (a third level) is followed by them: the templates
        show two levels, and its sub-bullets were dropped with no word ("authorization (agent <-->server)
        and download" under "POP" on CENG415 ch2 slide 50, run e9bf54346d5e, row 196)."""
        if not isinstance(value, list):
            return value
        flat: list[object] = []
        for entry in value:
            flat.append(_plain(entry))
            if isinstance(entry, dict) and isinstance(entry.get("sub"), list):
                flat += cls._sub(entry["sub"])
        return flat


def _items(value: object) -> object:
    """An item may be written as a plain string or as {"text": ..., "sub": [...]}."""
    if isinstance(value, list):
        return [{"text": entry} if isinstance(entry, str) else entry for entry in value]
    return value


class Column(BaseModel):
    heading: str = ""
    items: list[Item] = Field(default_factory=list)

    @field_validator("items", mode="before")
    @classmethod
    def _coerce_items(cls, value: object) -> object:
        return _items(value)


Layout = Literal["title", "bullets", "steps", "two_column", "table", "callout", "quiz", "figure", "cards",
                 "key_point", "process", "cycle", "hub", "pyramid", "timeline", "matrix", "blocks", "hexagons",
                 "explained"]


def uneven_rows(headers: list[str], rows: list[list[str]]) -> bool:
    """True when the rows of a table do not all have the same number of cells (as the headers, if any)."""
    widths = {len(row) for row in rows} | ({len(headers)} if headers else set())
    return len(widths) > 1


# The fields each template layout puts on the slide (render.py). "title" and "figures" are checked elsewhere.
CONTENT_FIELDS = ("subtitle", "text", "items", "left", "right", "headers", "rows", "question", "options",
                  "explanation")
SHOWN_FIELDS: dict[str, set[str]] = {
    "title": {"subtitle"},
    "bullets": {"items", "text"},      # text: the lead in sentence above the points (row 318)
    "steps": {"items", "text"},        # text: the slide's lead in sentence above the steps (row 301)
    "two_column": {"left", "right", "text"},     # text: a line under both columns (row 174)
    "table": {"text", "items", "headers", "rows"},      # items: the slide's points above the table (row 268)
    "callout": {"text", "items"},
    # Row 251: points as a grid of cards, and one main point shown large with its sub-points.
    "cards": {"items", "text"},
    "key_point": {"text", "items"},
    # Diagram layouts (smart.py): the points drawn as shapes; text is the lead line, or the middle of a
    # cycle or a hub.
    "process": {"items", "text"},
    "cycle": {"items", "text"},
    "hub": {"items", "text"},
    "pyramid": {"items", "text"},
    "timeline": {"items", "text"},
    "matrix": {"items", "text"},
    "blocks": {"items", "text"},
    "hexagons": {"items", "text"},
    # Explain with an animation (explain_scene.py): set by code, never by the model.
    "explained": {"items"},
    "figure": {"text"},
    "quiz": {"question", "options", "explanation"},
}


class SlideSpec(BaseModel):
    """One slide as described by the model in template mode."""
    layout: Layout
    title: str = ""
    bridge: str = ""
    subtitle: str = ""
    text: str = ""
    items: list[Item] = Field(default_factory=list)
    left: Optional[Column] = None
    right: Optional[Column] = None
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    question: str = ""
    options: list[str] = Field(default_factory=list)
    answer_index: int = 0
    explanation: str = ""
    figures: list[str] = Field(default_factory=list)     # ids of the slide's figures, placed by code
    # Decorative artwork for a PDF cover or divider, assigned by the pipeline.
    title_art: bool = False
    # Code-selected placement for a source picture that was too small in the default layout.
    source_figure_focus: bool = False
    # The lecturer removed every text but the title in Edit text: the slide is kept with only
    # its title, so what the layout needs no longer applies. Set by code (text_edits), never by the model.
    emptied: bool = False
    # PDF to Slides: the picture shows the slide's points, so its lead is a short note in a dotted box
    # under it (pdf_layout.picture_tells). Set by code only.
    picture_note: bool = False
    # The timed builds of an explained slide (explain_scene.plan): set by code only.
    builds: dict = Field(default_factory=dict)
    # Presentation role assigned by the PDF planner.
    worked_stage: Literal["", "problem", "derivation", "substitution", "result"] = ""

    model_config = {"extra": "ignore"}

    @field_validator("items", mode="before")
    @classmethod
    def _coerce_items(cls, value: object) -> object:
        return _items(value)

    @field_validator("figures", mode="before")
    @classmethod
    def _coerce_figures(cls, value: object) -> object:
        return [value] if isinstance(value, str) else value

    def problems(self, allowed_layouts: list[str]) -> list[str]:
        """Rules that the JSON types alone can not express."""
        issues: list[str] = []
        if self.layout not in allowed_layouts and self.layout != "explained":   # code's own layout
            issues.append(f"layout '{self.layout}' is not in the allowed list {allowed_layouts}")
        if self.emptied:
            return issues
        # A field the layout does not show would vanish from the slide with no check noticing it
        # (run 5e0fc2abf03c, slide 12: a caption put in "items" of a figure slide).
        shown = SHOWN_FIELDS[self.layout]
        for name in CONTENT_FIELDS:
            if name not in shown and getattr(self, name):
                issues.append(f"layout '{self.layout}' does not show '{name}', so that text would be lost. "
                              f"Put it in a field this layout shows ({', '.join(sorted(shown))}) or choose "
                              "another layout")
        if self.layout in ("process", "cycle", "hub", "pyramid", "timeline", "matrix", "blocks", "hexagons"):
            from .smart import problems as diagram_problems
            issues += diagram_problems(self)
        if self.layout == "cards" and not 2 <= len(self.items) <= MAX_CARDS:
            issues.append(f"layout 'cards' needs 2 to {MAX_CARDS} items. Use 'bullets' for more points")
        if self.layout == "key_point" and not (self.text.strip() and self.items):
            issues.append("layout 'key_point' needs the main point in 'text' and its sub-points in 'items'")
        elif self.layout == "key_point" and any(item.sub for item in self.items):
            issues.append("layout 'key_point' shows one level under the main point. Use 'bullets' or 'cards' "
                          "for deeper sub-points")
        if self.layout in ("bullets", "steps") and not self.items:
            issues.append(f"layout '{self.layout}' needs a non empty items list")
        elif self.layout == "steps" and len(self.items) < 2:
            issues.append("layout 'steps' needs at least two items. Use 'bullets' for a single point")
        if self.layout == "two_column" and not (self.left and self.right):
            issues.append("layout 'two_column' needs both left and right")
        if self.layout == "table" and not self.rows:
            issues.append("layout 'table' needs rows")
        elif self.layout == "table" and uneven_rows(self.headers, self.rows):
            issues.append("layout 'table' needs every row to have the same number of cells as the headers")
        if self.layout == "figure" and not self.figures:
            issues.append("layout 'figure' needs at least one figure id in 'figures'")
        if self.layout in NO_FIGURE_LAYOUTS and self.figures:
            issues.append(f"layout '{self.layout}' can not show figures. Use the 'figure' layout for a title "
                          "with figures, or another layout that has room for them")
        if self.layout == "quiz":
            if not self.question or len(self.options) < 2:
                issues.append("layout 'quiz' needs a question and at least two options")
            elif not 0 <= self.answer_index < len(self.options):
                issues.append("quiz answer_index does not point at an option")
        return issues


class RunRequest(BaseModel):
    deck_id: str
    slides: list[int] = Field(default_factory=list)
    provider: str
    model: str
    theme: Theme
    knobs: dict = Field(default_factory=dict)
    label: str = ""
