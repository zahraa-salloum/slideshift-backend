"""Text on a slide that the audience can not see: the same colour as what is behind it (white on
white), too small to read, or off the slide.

Such text is read like the rest of the slide, so it reaches the model and can end up on the new
slides. A line in white on a white slide of the injection deck (FAILURE_TESTS case 1, run
c38a12e7c47f) became a bullet any student could read (row 361). It is not removed: the lecturer is
told at upload and decides.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pymupdf

ZOOM = 0.75          # enough to tell a box of one colour, cheap on a deck of 150 pages
SAME = 40            # colour distance (sum of the three channels) still counted as the text's own colour
COVERED = 0.97       # share of the box in the text's own colour that means nothing else is there
TINY_PT = 3.0        # text smaller than this can not be read on a projected slide
MIN_CHARS = 3


def _rgb(value: int) -> tuple[int, int, int]:
    return (value >> 16) & 255, (value >> 8) & 255, value & 255


def _same_colour_share(pixels: np.ndarray, box: pymupdf.Rect, colour: tuple[int, int, int]) -> float:
    """The share of the pixels inside `box` (page points) that are the text's own colour. Visible text
    covers well under half of its box; text in the colour of what is behind it covers all of it."""
    height, width = pixels.shape[:2]
    x0, y0 = max(int(box.x0 * ZOOM), 0), max(int(box.y0 * ZOOM), 0)
    x1, y1 = min(int(box.x1 * ZOOM) + 1, width), min(int(box.y1 * ZOOM) + 1, height)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    part = pixels[y0:y1, x0:x1, :3].astype(np.int16)
    distance = np.abs(part - np.array(colour, dtype=np.int16)).sum(axis=2)
    return float((distance <= SAME).mean())


def find(pdf_path: Path) -> list[tuple[int, str, str]]:
    """[(page number from 1, the hidden text, why)] of a PDF, one entry per line of text."""
    found: list[tuple[int, str, str]] = []
    with pymupdf.open(pdf_path) as doc:
        for number, page in enumerate(doc, start=1):
            pixels = None
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    spans = [span for span in line["spans"] if span["text"].strip()]
                    text = " ".join(" ".join(span["text"].split()) for span in spans).strip()
                    if len(text.replace(" ", "")) < MIN_CHARS:
                        continue
                    box = pymupdf.Rect(line["bbox"])
                    if not box.intersects(page.rect):
                        found.append((number, text, "outside the slide"))
                    elif max(span["size"] for span in spans) < TINY_PT:
                        found.append((number, text, "too small to read"))
                    else:
                        if pixels is None:
                            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM), alpha=False)
                            pixels = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
                                pixmap.height, pixmap.width, pixmap.n)
                        colours = {span["color"] for span in spans}
                        if len(colours) == 1 and _same_colour_share(pixels, box, _rgb(colours.pop())) >= COVERED:
                            found.append((number, text, "the same colour as what is behind it"))
    return found


def _words(text: str) -> str:
    return " ".join(text.lower().split())


def warnings(found: list[tuple[int, str, str]], read: dict[int, str]) -> list[str]:
    """The upload notes for hidden text, given the text read from each slide ({number: text}). Text
    that was read can reach the new slides, so the lecturer is warned; text the reader already left
    out (a PDF line that shows nothing on the page) is only named. Neither stops anything."""
    kept = [entry for entry in found if _words(entry[1]) in _words(read.get(entry[0], ""))]
    dropped = [entry for entry in found if entry not in kept]
    notes = []
    if kept:
        notes.append(f"{_where(kept)} text that can not be seen on the slide: {_examples(kept)}. It is read like "
                     "the rest of the slide, so it can appear on your new slides. If it should not be there, "
                     "delete it from the deck and upload it again.")
    if dropped:
        notes.append(f"{_where(dropped)} text that can not be seen on the slide, so it was left out: "
                     f"{_examples(dropped)}.")
    return notes


def _where(found: list[tuple[int, str, str]]) -> str:
    pages = sorted({number for number, _, _ in found})
    shown = ", ".join(map(str, pages[:12])) + (" ..." if len(pages) > 12 else "")
    return f"Slide {shown} has" if len(pages) == 1 else f"Slides {shown} have"


def _examples(found: list[tuple[int, str, str]]) -> str:
    one = len({number for number, _, _ in found}) == 1
    texts: dict[str, tuple[int, str]] = {}
    for number, text, why in found:
        texts.setdefault(text, (number, why))
    shown = "; ".join(f'"{text[:70]}{"..." if len(text) > 70 else ""}" ({why}' + ("" if one else f", slide {number}") + ")"
                      for text, (number, why) in list(texts.items())[:3])
    return shown + (" and more" if len(texts) > 3 else "")
