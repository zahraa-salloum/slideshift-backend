"""PDF to Slides: how a slide's words and its picture share the slide (Razan, 4 December 2026).

Her own document made into a deck (run ff28de1a4a70) showed three faults, all decided here by code:

* the page's caption ("Figure 6. How December runs ended ...") was a bullet beside the figure it names,
* a picture that already shows the slide's steps (OCR Check, Academic Review, Lecturer Review) sat
  beside the same steps written out again as long points,
* a picture beside the text had half the slide, so its labels were too small to read.

The model still decides what the slide shows. Code decides that a caption is not a point, that a
picture which shows the points carries the slide with one short line under it in a dotted box, and
that a picture beside text gets the larger side.
"""
from __future__ import annotations

import re

from .schemas import SlideIR, SlideSpec

# "Figure 6." "Fig. 2:" "Table 1." at the start of a line: the page's caption of a figure or a table.
CAPTION = re.compile(r"^\s*(?:figure|fig\.|table)\s*\d+[a-z]?\s*[.:]", re.IGNORECASE)
WORD = re.compile(r"[a-z][a-z0-9]+")
# Words that say nothing about what a step is, so a picture showing them proves nothing.
PLAIN = frozenset("""a an and are as at be by can each for from has have in into is it its of on or
so that the their then this to was were what when which with your our we you they""".split())
HEAD_WORDS = 4                  # a point without a "Name: detail" head is named by its first words
PICTURE_TELLS_SHARE = 0.6       # the picture shows the head of at least this share of the points (3 of 5)
MIN_POINTS = 2
MAX_NOTE_WORDS = 30             # the line kept under the picture; a longer lead is left off
TEXT_LAYOUTS = frozenset({"bullets", "steps", "cards", "key_point"})


def drop_captions(spec: SlideSpec) -> SlideSpec:
    """A slide that shows a figure keeps no "Figure N." line as a point or as its lead: the line
    is the page's caption of that figure, not something to teach. A title that starts with one
    keeps only the words after it."""
    found = CAPTION.match(spec.title)
    if found and spec.title[found.end():].strip():
        # The caption became the title ("Figure 6. How December Runs Ended", run f3cf561fe836 slide 11).
        # Its first sentence only: "How December runs ended. PDF to Slides: 37 runs. V" (run 3ae743a6645f).
        rest = spec.title[found.end():].strip()
        spec = spec.model_copy(update={"title": re.split(r"(?<=[a-z])\.\s", rest, maxsplit=1)[0].rstrip(".")})
    first = re.split(r"(?<=[a-z])\.\s+(?=[A-Z])", spec.title, maxsplit=1)
    if len(first) == 2 and first[0].strip():
        # A title of two sentences is a caption cut to fit: its first sentence is the title.
        spec = spec.model_copy(update={"title": first[0].strip()})
    if not spec.figures:
        return spec
    items = [item for item in spec.items if not CAPTION.match(item.text)]
    text = "\n".join(line for line in spec.text.splitlines() if not CAPTION.match(line))
    if len(items) == len(spec.items) and text == spec.text:
        return spec
    return spec.model_copy(update={"items": items, "text": text})


def _words(text: str) -> set[str]:
    return {word for word in WORD.findall(text.casefold()) if word not in PLAIN}


def _head(text: str) -> set[str]:
    """The name of a point: before its colon, or its first words."""
    name, colon, _ = text.partition(":")
    if colon and len(name.split()) <= 6:
        return _words(name)
    return _words(" ".join(text.split()[:HEAD_WORDS]))


def picture_tells(spec: SlideSpec, slide: SlideIR) -> SlideSpec:
    """One picture whose words name most of the slide's points carries the slide: the picture large
    under the title, the slide's short lead in a dotted box under it, the points left off (they are
    the picture's own labels, said again). Otherwise the slide is unchanged."""
    if spec.layout not in TEXT_LAYOUTS or len(spec.items) < MIN_POINTS:
        return spec
    from .checks.text_source import is_protected
    if any(is_protected(item.text) or any(is_protected(sub) for sub in item.sub or []) for item in spec.items):
        return spec               # an equation or a table row is never left to a picture (Razan, 4 December 2026)
    placed = [figure for figure in slide.figures if figure.id in spec.figures]
    if len(placed) != 1:
        return spec
    # Only a generated picture, read by OCR: it was drawn from the slide's own points, so it says them again.
    # The PDF's own diagram keeps its points beside it, with what they add (test_pdf_illustrated_opening).
    seen = set(placed[0].picture_words)
    if not seen:
        return spec
    heads = [_head(item.text) for item in spec.items]
    shown = sum(1 for head in heads if head and head & seen)
    if shown < PICTURE_TELLS_SHARE * len(heads):
        return spec
    lead = " ".join(spec.text.split())
    if len(lead.split()) > MAX_NOTE_WORDS:
        lead = ""
    return SlideSpec(layout="figure", title=spec.title, text=lead, figures=list(spec.figures), picture_note=True)


def larger_picture(spec: SlideSpec, slide: SlideIR) -> SlideSpec:
    """One picture beside text gets the larger side of the slide (the figure focus layout)."""
    placed = [figure for figure in slide.figures if figure.id in spec.figures]
    if len(placed) != 1 or spec.layout in ("figure", "table", "title", "quiz", "two_column"):
        return spec
    return spec.model_copy(update={"source_figure_focus": True})
