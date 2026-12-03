"""Text in pictures (OCR), read at upload with RapidOCR (local, no model call, no cost).

A slide can hold its text as a picture: a scanned page, or a screenshot of a question (CENG415 ch1
slide 23). Before, such a slide reached the model only as its picture, and the text checks had
nothing to compare with (row 167). Now each picture figure that is mostly text is read:

* on a slide with no text of its own, the picture's text becomes the slide's text (marked
  `from_picture`), so the model writes it and the checks compare against it. The pictures that hold
  it become optional, like a scanned page;
* on a slide with text, the picture's text is attached to the picture (`SlideElement.figure`): the
  model may show the picture or write its text, and the checks only ask for the text when the
  picture is not on the page.

Lines read with low confidence are left out of the slide's text, so a misread word never becomes a
"lost text" failure. The deck notes say which slides were read from pictures, so the lecturer checks
them. Reading a page takes a few seconds, so a time budget stops a deck of scans from making the
upload wait for minutes; the slides left over are read when the first run of the deck starts, in the
worker, several at a time (`read_left`, row 320). Before, they were read by the AI from their picture
and every line it wrote failed "No added text": 20 of the 41 failed slides of EECE 490 C4 (run
2d1f2fcecb5d), whose upload spent its 90 seconds by slide 31.
"""
from __future__ import annotations

import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing import get_context
from pathlib import Path

import pymupdf

from .schemas import Paragraph, SlideElement, SlideIR

OCR_ZOOM = 3.0          # points to pixels: small slide text needs this to be read with its spaces
MIN_CONFIDENCE = 0.85   # a line read with less is not used: "soy *al) siasn ..." came back at 0.67
TEXT_SHARE = 0.2        # a picture with at least this share of its area in text lines is a text picture
MIN_SIDE_PX = 24        # smaller pictures are icons
BUDGET_SECONDS = 90.0   # the most a deck's upload spends reading pictures
WORKERS = max(1, min(6, (os.cpu_count() or 2) // 3))    # at a run, slides read at once...
THREADS = 2             # ...each with this many OCR threads
# Raise it with every change to what is read from a picture: the slides read by an older version are
# read again at their deck's next run (row 321). 1: row 320. 2: row 330, a small picture alone on a
# slide is no scanned page.
VERSION = 2
TITLE_BAND = 0.2        # a one or two line picture in this top share of a page with no title is its title
_BULLET = re.compile(r"^[•·▪◦‣●○■□❖➢►\-–*]\s*")
_ITEM = re.compile(r"^([a-zA-Z]|\d{1,2})[.)]\s")       # "a. When ...", "2) ...": a list item starts here
_engine = None


@dataclass
class Line:
    text: str
    box: pymupdf.Rect        # in page points
    confidence: float


def _get_engine():
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _engine = RapidOCR()
    return _engine


def _image(page: pymupdf.Page, rect: pymupdf.Rect):
    import numpy as np
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(OCR_ZOOM, OCR_ZOOM), clip=rect, alpha=False)
    return np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, pixmap.n)


def text_share(page: pymupdf.Page, rect: pymupdf.Rect) -> float:
    """The share of `rect` covered by text lines, from the fast detection step alone."""
    found, _ = _get_engine()(_image(page, rect), use_det=True, use_cls=False, use_rec=False)
    if not found:
        return 0.0
    area = rect.width * rect.height * OCR_ZOOM * OCR_ZOOM
    covered = 0.0
    for box in found:
        xs, ys = [point[0] for point in box], [point[1] for point in box]
        covered += (max(xs) - min(xs)) * (max(ys) - min(ys))
    return min(1.0, covered / area) if area else 0.0


def read_bytes(png: bytes) -> list[str]:
    """The text lines read from raw PNG/JPEG bytes, in reading order (local RapidOCR, no model)."""
    import io
    import numpy as np
    from PIL import Image

    arr = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
    found, _ = _get_engine()(arr, use_cls=False)
    lines = []
    for box, text, confidence in found or []:
        xs, ys = [point[0] for point in box], [point[1] for point in box]
        lines.append(Line(text=" ".join(str(text).split()), confidence=float(confidence),
                          box=pymupdf.Rect(min(xs), min(ys), max(xs), max(ys))))
    return [line.text for line in _reading_order([line for line in lines if line.text])]


def read(page: pymupdf.Page, rect: pymupdf.Rect) -> list[Line]:
    """The text lines in `rect`, in reading order, with their boxes in page points."""
    # No angle classifier: slide text is upright, and the classifier turned good lines upside down
    # ("soy *al) siasn buyoms-iayoed ...") on CENG415 ch1 slide 23.
    found, _ = _get_engine()(_image(page, rect), use_cls=False)
    lines = []
    for box, text, confidence in found or []:
        xs, ys = [point[0] for point in box], [point[1] for point in box]
        lines.append(Line(text=" ".join(str(text).split()), confidence=float(confidence),
                          box=pymupdf.Rect(rect.x0 + min(xs) / OCR_ZOOM, rect.y0 + min(ys) / OCR_ZOOM,
                                           rect.x0 + max(xs) / OCR_ZOOM, rect.y0 + max(ys) / OCR_ZOOM)))
    return _reading_order([line for line in lines if line.text])


def _reading_order(lines: list[Line]) -> list[Line]:
    """Pieces of one visual line (same height) joined left to right, the lines top to bottom."""
    rows: list[list[Line]] = []
    for line in sorted(lines, key=lambda item: (item.box.y0 + item.box.y1) / 2):
        middle = (line.box.y0 + line.box.y1) / 2
        row = rows[-1] if rows else None
        if row and abs(middle - (row[0].box.y0 + row[0].box.y1) / 2) < 0.5 * row[0].box.height:
            row.append(line)
        else:
            rows.append([line])
    joined = []
    for row in rows:
        row.sort(key=lambda item: item.box.x0)
        box = pymupdf.Rect(row[0].box)
        for item in row[1:]:
            box |= item.box
        joined.append(Line(text=" ".join(item.text for item in row), box=box,
                           confidence=min(item.confidence for item in row)))
    return joined


def paragraphs(lines: list[Line]) -> list[Paragraph]:
    """Lines as paragraphs: a bullet mark makes a bullet, and a line that goes on from the one
    above (same indent, starts in lower case, the one above not ending a sentence) joins it."""
    found: list[Paragraph] = []
    lefts: list[float] = []
    for line in lines:
        bullet = bool(_BULLET.match(line.text))
        text = _BULLET.sub("", line.text).strip()
        # A fragment (a label inside a pictured diagram, "users", "N DS.", or the wrapped end of a
        # line, "Mbps.") is no text the slide must show, and would fail "No lost text" for nothing.
        if len(re.findall(r"[A-Za-z]{2,}", text)) < 2:
            continue
        previous = found[-1] if found else None
        if (previous and not bullet and not _ITEM.match(text) and text[:1].islower()
                and previous.text[-1:] not in ".:?!"
                and abs(line.box.x0 - lefts[-1]) < 2 * line.box.height):
            previous.text += " " + text
            continue
        found.append(Paragraph(text=text, bullet=bullet))
        lefts.append(line.box.x0)
    return found


def read_slides(pdf_path: Path, slides: list[SlideIR]) -> list[str]:
    """Read the text pictures of every slide (pages and slides in the same order). Returns notes
    for the deck's warnings."""
    started = time.perf_counter()
    read_from: list[int] = []
    skipped: list[int] = []
    with pymupdf.open(pdf_path) as doc:
        for slide, page in zip(slides, doc):
            found = candidates(slide)
            if found and time.perf_counter() - started > BUDGET_SECONDS:
                skipped.append(slide.number)
                continue
            slide.pictures_read = VERSION
            if found and _read_slide(slide, page, found):
                read_from.append(slide.number)
    notes = []
    if read_from:
        notes.append(f"Text read from pictures on slide{'s' if len(read_from) > 1 else ''} "
                     f"{_numbers(read_from)}. Check it in the editor after the run.")
    if skipped:
        notes.append(f"The pictures of slide{'s' if len(skipped) > 1 else ''} {_numbers(skipped)} are read when "
                     "the first project of this deck starts, to keep the upload short.")
    return notes


def candidates(slide: SlideIR) -> list:
    """The figures of a slide that may be pictures of text. A figure cut out with shapes but with no
    text of its own counts: EECE 490 C4 slides 25, 48 and 197 are screenshots of text with a few lines
    drawn over them, and were never read (row 320)."""
    if slide.picture_page:
        return []                  # read whole by scanned.py
    return [figure for figure in slide.figures if (not figure.drawn or not figure.labels) and not figure.cover
            and figure.vision_kind != "equation"
            and figure.box and min(figure.width, figure.height) >= MIN_SIDE_PX]


def read_left(pdf_path: Path, slides: list[SlideIR], progress: Callable[[int, int], None] | None = None,
              cancelled: Callable[[], bool] = lambda: False) -> list[int]:
    """Read the pictures of the slides the upload left (row 320), and of the slides an older version
    read (row 321), several at a time. Every slide read is marked with VERSION, found or not, so no
    run reads it again until the reader changes. Returns the slides whose text grew."""
    from concurrent.futures import ProcessPoolExecutor, as_completed

    todo = [slide for slide in slides if slide.pictures_read < VERSION and not slide.picture_page]
    for slide in todo:
        forget(slide)
    jobs_left = [slide for slide in todo if candidates(slide)]
    for slide in todo:
        if slide not in jobs_left:
            slide.pictures_read = VERSION
    if not jobs_left:
        return []
    grew = []
    # Start a fresh interpreter because the parent may already have native OCR threads.
    with ProcessPoolExecutor(min(WORKERS, len(jobs_left)), initializer=_start_worker,
                             mp_context=get_context("spawn")) as pool:
        jobs = {pool.submit(_read_one, (str(pdf_path), slide.model_dump_json())): slide for slide in jobs_left}
        for done, job in enumerate(as_completed(jobs), start=1):
            if cancelled():
                pool.shutdown(cancel_futures=True)
                return grew
            slide = jobs[job]
            read, added = job.result()
            for name in SlideIR.model_fields:
                setattr(slide, name, getattr(read, name))
            slide.pictures_read = VERSION
            if added:
                grew.append(slide.number)
            if progress:
                progress(done, len(jobs_left))
    return sorted(grew)


def forget(slide: SlideIR) -> None:
    """Undo an older reading, so the slide is read again from its pictures: its text read from pictures
    goes. Whether a picture is optional (`scan`) is set again by the reading of that picture; it is
    also set when the figures are cut out (a scanned page), so it is not cleared here. A picture an
    older reading took out as a copy of the slide's own text (row 203) stays out: reading it again
    would take it out again."""
    slide.elements = [element for element in slide.elements if not element.from_picture]
    for index, element in enumerate(slide.elements, start=1):
        element.id = f"s{slide.number}e{index}"


def _start_worker() -> None:
    global _engine
    from rapidocr_onnxruntime import RapidOCR
    _engine = RapidOCR(intra_op_num_threads=THREADS)


def _read_one(job: tuple[str, str]) -> tuple[SlideIR, bool]:
    path, data = job
    slide = SlideIR.model_validate_json(data)
    with pymupdf.open(path) as doc:
        added = _read_slide(slide, doc[slide.number - 1], candidates(slide))
    return slide, added


PROSE_WORDS = 0.7         # share of a picture's words that must be real words (letters only)
PROSE_CONFIDENCE = 0.95   # and the least mean confidence, for its text to stand in for it


def _reads_as_text(lines: list[Line]) -> bool:
    words = [word for line in lines for word in line.text.split()]
    if len(words) < 6:
        return False
    real = sum(1 for word in words if re.fullmatch(r"[A-Za-z][a-z]*[.,:;?!)]?", word.strip("(\"'")))
    confidence = sum(line.confidence for line in lines) / len(lines)
    return real / len(words) >= PROSE_WORDS and confidence >= PROSE_CONFIDENCE


SAME_TEXT = 0.9           # share of a picture's words found in one text box of the slide


def _already_text(lines: list[Line], slide: SlideIR) -> bool:
    """Whether one text box of the slide already holds the words of the picture."""
    words = re.findall(r"[^\W_]+", " ".join(line.text for line in lines).lower())
    for element in slide.elements:
        if element.from_picture or element.kind not in ("text", "title"):
            continue
        own = set(re.findall(r"[^\W_]+", element.text.lower()))
        if words and sum(word in own for word in words) >= SAME_TEXT * len(words):
            return True
    return False


def _numbers(numbers: list[int]) -> str:
    return ", ".join(map(str, numbers[:12])) + (" ..." if len(numbers) > 12 else "")


def _read_slide(slide: SlideIR, page: pymupdf.Page, candidates: list) -> bool:
    """Read the slide's text pictures into its text. True when any text was added."""
    from .figures import SCAN_AREA

    own_text = bool(slide.elements)
    added = False
    for figure in sorted(candidates, key=lambda item: (item.box[1], item.box[0])):
        rect = pymupdf.Rect(figure.box)
        # A slide with no text is a scanned page only when its picture covers most of it, as when the
        # figures are cut out (figures.SCAN_AREA). The tweet on EECE 503P C0 slide 21 covers 15% of its
        # slide: taken for the scanned page, the model was told to leave it out and wrote its two lines
        # as a callout (run 9db95dd785f7, row 330). Such a picture is the slide's content: it shows,
        # with its text attached to it.
        whole = rect.width * rect.height >= SCAN_AREA * page.rect.width * page.rect.height
        scan = not own_text and whole
        alone = not own_text and not whole
        if text_share(page, rect) < TEXT_SHARE:
            # A page-sized picture with little text is an illustration, not a scanned page: marked as
            # one when it was cut out, the model was told to leave it out (EECE 503P C0 slide 75, row 337).
            if scan:
                figure.scan = False
            continue
        lines = [line for line in read(page, rect) if line.confidence >= MIN_CONFIDENCE]
        if not lines:
            continue
        # Beside the slide's own text, a picture's text is offered in place of the picture only when it
        # reads as sentences, read surely. A screenshot of a console (slide 40) came back as
        # "[i32.2@4.8.32]" and "3e hops", which must never replace the picture.
        prose = _reads_as_text(lines)
        if not scan and not prose and not alone:
            continue
        # A picture of a line the slide already has as text is no figure: "Extending the host to host
        # delivery service ..." on CENG415 ch3 slide 8 was a picture over its own text box, and showed
        # twice (row 203).
        if not scan and _already_text(lines, slide):
            slide.figures = [kept for kept in slide.figures if kept is not figure]
            continue
        # A page that is one screenshot of a console is no scanned page either: its text was written out
        # in place of the picture, misread ("ESTABLISHEL", "Enuoi"), and ran off the slide (CENG415 ch2
        # slide 71, run 8bafe4764f57, row 193). Its text stays attached to the picture, which must show.
        console = scan and not prose
        number = len(slide.elements) + 1
        title_like = (scan and not slide.title and len(lines) <= 2
                      and rect.y0 <= page.rect.y0 + TITLE_BAND * page.rect.height)
        if title_like:
            slide.title = " ".join(line.text for line in lines)
            slide.elements.insert(0, SlideElement(id=f"s{slide.number}e{number}", kind="title", text=slide.title,
                                                  from_picture=True))
        else:
            found = paragraphs(lines)
            if not found:
                continue
            slide.elements.append(SlideElement(id=f"s{slide.number}e{number}", kind="text",
                                               text="\n".join(paragraph.text for paragraph in found),
                                               paragraphs=found, from_picture=True,
                                               figure="" if scan and not console else figure.id))
        if console or alone:
            figure.scan = False     # the picture shows the text, so it must be on the page
        elif scan:
            figure.scan = True      # the text is written out, so showing the picture is optional
        added = True
    for index, element in enumerate(slide.elements, start=1):
        element.id = f"s{slide.number}e{index}"
    return added
