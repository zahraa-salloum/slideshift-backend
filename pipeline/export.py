"""Downloads of a template mode run as one file: all its slides as a PDF or as a PowerPoint deck.

Both are made from the pages as they are now, edits included, in slide order, without the slides
deleted by an edit. The PDF is each slide printed by the browser, joined into one file. The PPTX
is editable: every slide is rebuilt from its page as PowerPoint text boxes, lists, tables, shapes
and pictures at the places they have on the page (pptx_export.py). It opens in PowerPoint and in
Google Slides.
"""
from __future__ import annotations

import base64
import re

import pymupdf

from . import pipeline
from .checks import LayoutChecker


def deck_pages(run: dict, repeat: int) -> list[str]:
    """The HTML of each slide of the run that has a page, in slide order, without deleted slides."""
    if run["knobs"]["output_mode"] != "template":
        raise ValueError("Only a template mode run is a deck of slides.")
    folder = pipeline._run_dir(run["id"])
    entries = sorted((entry for entry in run["results"] if entry["repeat"] == repeat
                      and entry.get("has_html") and not entry.get("deleted")), key=lambda entry: entry["slide"])
    pages = [(folder / f"s{entry['slide']}_r{repeat}.html") for entry in entries]
    pages = [path.read_text(encoding="utf-8") for path in pages if path.exists()]
    if not pages:
        raise ValueError("This run has no slides to download.")
    closing = thank_you_page(run, len(pages))
    return pages + ([closing] if closing else [])


THANK_YOU = "Thank you"


def thank_you_page(run: dict, count: int) -> str | None:
    """The closing slide of a course that ends its decks with a Thank you (knob thank_you, row 222):
    drawn by code in the cover style of the run's template, colours and logo, after `count` slides.
    None when the course does not ask for one."""
    knobs = run["knobs"]
    if not knobs.get("thank_you"):
        return None
    from .render import render_slide
    from .schemas import SlideSpec, Theme

    spec = SlideSpec(layout="title", title=THANK_YOU)
    return render_slide(spec, Theme(**run["theme"]), count + 1, count + 1, 1.0, knobs["min_font_px"], {},
                        footer=knobs.get("footer_text", ""), template=knobs.get("slide_template", "classic"),
                        template_css=knobs.get("slide_template_css") or None, logo=knobs.get("logo", ""),
                        logo_place=knobs.get("logo_place", "none"), font_name=knobs.get("font", ""),
                        as_cover=True)


GIF_SRC = re.compile(r"data:image/gif;base64,([A-Za-z0-9+/=]+)")


def still_page(html: str) -> str:
    """A page with every animation (an animated GIF figure) as its whole figure, for a PDF: a printed
    GIF shows whichever frame it is on when the page is printed."""
    from . import animate

    def frozen(match: re.Match) -> str:
        gif = base64.b64decode(match.group(1))
        if not animate.is_animation(gif):
            return match.group(0)
        return "data:image/png;base64," + base64.b64encode(animate.still(gif)).decode("ascii")

    return GIF_SRC.sub(frozen, html)


def deck_pdf(pages: list[str], browser: LayoutChecker) -> bytes:
    joined = pymupdf.open()
    for html in pages:
        data, _ = browser.pdf(still_page(html), slide=True)
        with pymupdf.open(stream=data, filetype="pdf") as one:
            joined.insert_pdf(one)
    return joined.tobytes()


def deck_pptx(pages: list[str], browser: LayoutChecker) -> bytes:
    """An editable PowerPoint deck: every slide rebuilt from its page (pptx_export.py)."""
    from . import pptx_export

    return pptx_export.build(pages, browser)


def download(run: dict, repeat: int, kind: str) -> tuple[bytes, str, str]:
    """(file, media type, file name) for a deck download. Raises ValueError or RuntimeError."""
    pages = deck_pages(run, repeat)
    with LayoutChecker() as browser:
        if kind == "pdf":
            return deck_pdf(pages, browser), "application/pdf", f"slides_{run['id']}.pdf"
        return (deck_pptx(pages, browser),
                "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                f"slides_{run['id']}.pptx")


def _same(a: str, b: str) -> bool:
    return " ".join(a.split()).casefold() == " ".join(b.split()).casefold()


def university_specs(entries: list[dict], slides: list) -> list[dict]:
    """The specs for the university template. A slide whose spec has no title (a model that put every
    line in the bullets) gets its first line as the title, since a slide's first line is its title, and
    a first slide that is a cover (a title and a few words) becomes the template's cover. Nothing is
    dropped but the cover's pictures: those are the old university logos, and the template has its own."""
    from . import figures

    by_number = {slide.number: slide for slide in slides}
    first = min(by_number) if by_number else None
    out: list[dict] = []
    for entry in entries:
        spec = {**entry["spec"], "figures": list(entry["spec"].get("figures") or [])}
        lines = [item["text"] for item in spec.get("items") or [] if item.get("text")]
        slide = by_number.get(entry["slide"])
        if not spec.get("title") and spec["layout"] in ("bullets", "callout") and lines:
            if entry["slide"] == first and slide is not None and figures.is_cover(slide):
                out.append({"layout": "title", "title": lines[0], "subtitle": "  |  ".join(lines[1:])})
                continue
            spec["title"] = lines[0]
            spec["items"] = [item for item in spec["items"] if item.get("text")][1:]
            if not spec["items"] and spec["figures"]:
                spec["layout"] = "figure"
        elif spec.get("title"):       # the title is not also the first bullet
            spec["items"] = [item for index, item in enumerate(spec.get("items") or [])
                             if not (index == 0 and _same(item.get("text", ""), spec["title"]))]
        out.append(spec)
    return out


def template_pptx(run: dict, repeat: int, info: dict, template: str = "aub") -> tuple[bytes, str, str]:
    """The slides in a university's PowerPoint template, with the lecturer's details (pptx_template.py).

    Built from each slide's spec, not its page: the template's layouts decide how it looks."""
    from . import edits, pptx_template
    from . import pipeline as pipe

    entries = sorted((entry for entry in run["results"] if entry["repeat"] == repeat and entry.get("spec")
                      and not entry.get("deleted")), key=lambda entry: entry["slide"])
    if not entries:
        raise ValueError("This run has no slides to download.")
    _, slides, _, sources = edits._context(run)
    sources, _ = edits.figure_choices(sources, [a for a in run.get("edits") or [] if a.get("repeat") == repeat],
                                      run["knobs"]["show_original"], edits.image_loader(run))
    data = pptx_template.build(university_specs(entries, slides), info, sources, template)
    return (data, "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            f"slides_{run['id']}.pptx")
