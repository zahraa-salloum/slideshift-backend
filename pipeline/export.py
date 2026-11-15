"""Downloads of a template mode run as one file: all its slides as a PDF or as a PowerPoint deck.

Both are made from the pages as they are now, edits included, in slide order, without the slides
deleted by an edit. The PDF is each slide printed by the browser, joined into one file. The PPTX
is editable: every slide is rebuilt from its page as PowerPoint text boxes, lists, tables, shapes
and pictures at the places they have on the page (pptx_export.py). It opens in PowerPoint and in
Google Slides.
"""
from __future__ import annotations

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
    return pages


def deck_pdf(pages: list[str], browser: LayoutChecker) -> bytes:
    joined = pymupdf.open()
    for html in pages:
        data, _ = browser.pdf(html, slide=True)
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
