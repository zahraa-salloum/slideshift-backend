"""Downloads of a template mode run as one file: all its slides as a PDF or as a PowerPoint deck.

Both are made from the pages as they are now, edits included, in slide order, without the slides
deleted by an edit. The PDF is each slide printed by the browser, joined into one file. The PPTX
holds one picture of each slide on a 16:9 slide: it looks exactly like the page, but its text can
not be edited in PowerPoint. A PPTX filled from PowerPoint templates, with real text, is the main
project's job (see Known limits in README.md).
"""
from __future__ import annotations

import io

import pymupdf

from . import pipeline
from .checks import LayoutChecker

SLIDE_INCHES = (13.333, 7.5)        # PowerPoint's 16:9 size, the shape of a 1280 by 720 slide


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
    return pages


def deck_pdf(pages: list[str], browser: LayoutChecker) -> bytes:
    joined = pymupdf.open()
    for html in pages:
        data, _ = browser.pdf(html, slide=True)
        with pymupdf.open(stream=data, filetype="pdf") as one:
            joined.insert_pdf(one)
    return joined.tobytes()


def deck_pptx(pages: list[str], browser: LayoutChecker) -> bytes:
    from pptx import Presentation
    from pptx.util import Inches

    if not browser.available:
        raise RuntimeError(browser.reason or "No browser is available to draw the slides")
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(SLIDE_INCHES[0]), Inches(SLIDE_INCHES[1])
    blank = deck.slide_layouts[6]
    for html in pages:
        _, shot, _ = browser.measure(html, 0)
        slide = deck.slides.add_slide(blank)
        slide.shapes.add_picture(io.BytesIO(shot), 0, 0, width=deck.slide_width, height=deck.slide_height)
    out = io.BytesIO()
    deck.save(out)
    return out.getvalue()


def download(run: dict, repeat: int, kind: str) -> tuple[bytes, str, str]:
    """(file, media type, file name) for a deck download. Raises ValueError or RuntimeError."""
    pages = deck_pages(run, repeat)
    with LayoutChecker() as browser:
        if kind == "pdf":
            return deck_pdf(pages, browser), "application/pdf", f"slides_{run['id']}.pdf"
        return (deck_pptx(pages, browser),
                "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                f"slides_{run['id']}.pptx")
