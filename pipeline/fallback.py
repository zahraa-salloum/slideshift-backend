"""A page built by code from the slide's own text and pictures, when no reply of the model could be used.

A slide whose replies all failed had no page: the lecturer saw "No page was made for this slide" and had
to ask for a change or delete it. EECE 503P C0 slides 64 (the reply was cut off twice) and 65 (a title
with figures, twice) were left so in run e968b3975bea (row 336). Every slide now gets a page: the
title, the slide's points as bullets (sub-points under their point), its table, and its pictures. No
model call, and every word is the slide's own, so the text checks pass on it; the format check says it
was built by code, so the lecturer can still ask for a better one.
"""
from __future__ import annotations

from .schemas import SlideIR, SlideSpec

NOTE = ("No reply of the model could be used, so this page was built by code from the slide's own text "
        "and pictures. Ask for a change to have the model lay it out again.")


def source_spec(slide: SlideIR, allowed: list[str]) -> SlideSpec | None:
    """The plainest page that shows everything on `slide`, in a layout the course allows (`allowed`, the
    knob components). None when no such layout can hold it."""
    def fits(spec: SlideSpec) -> bool:
        return spec.layout in allowed and not spec.problems(allowed)

    figures = [figure.id for figure in slide.figures if not (figure.logo or figure.cover or figure.slot or figure.scan)]
    title = slide.title or next((element.text for element in slide.elements if element.kind == "title"), "")
    items: list[dict] = []
    rows: list[list[str]] = []
    for element in slide.elements:
        if element.kind in ("title", "notes") or (element.figure and element.figure in figures):
            continue
        if element.kind == "table":
            rows += [[cell.strip() for cell in line.split("|")] for line in element.text.splitlines() if line.strip()]
            continue
        for paragraph in element.paragraphs or []:
            if paragraph.level > 0 and items:
                items[-1]["sub"].append(paragraph.text)
            else:
                items.append({"text": paragraph.text, "sub": [], "bullet": paragraph.bullet})
        if not element.paragraphs and element.text.strip():
            items += [{"text": line.strip(), "sub": [], "bullet": False}
                      for line in element.text.splitlines() if line.strip()]
    if rows and len(rows) >= 2:
        width = max(len(row) for row in rows)
        table = [row + [""] * (width - len(row)) for row in rows]
        spec = SlideSpec(layout="table", title=title, items=items, headers=table[0], rows=table[1:], figures=figures)
        if fits(spec):
            return spec
    items += [{"text": " | ".join(cell for cell in row if cell), "sub": [], "bullet": False} for row in rows]
    text = "\n".join(item["text"] for item in items)
    tries = [SlideSpec(layout="bullets", title=title, items=items, figures=figures)] if items else []
    tries += [SlideSpec(layout="figure", title=title, text=text, figures=figures)] if figures else []
    tries += [SlideSpec(layout="title", title=title, subtitle=text)] if not figures else []
    return next((spec for spec in tries if fits(spec)), None)
