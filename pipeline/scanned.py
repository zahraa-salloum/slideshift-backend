"""Picture-only pages: a deck whose every page is one picture of the slide (row 315).

A deck put through a converter or printed as images (EECE 490 C2: 117 pages made by ReportLab, each a
1600 x 900 picture) has no text and no figures. The AI read every slide from its picture, the checks
had no text to compare with, and the lecture could show none of the slide's pictures. One figure
section with no figure then failed the whole lecture (row 314).

Such a page is marked at upload (`mark`), which is quick. Its text and figures are read when a run
first needs them (`read`), in the worker, since reading a page takes about three seconds, and kept in
deck.json, so the next run of the deck reads nothing:
* the text, by OCR of the whole page (RapidOCR, local, no model call, no cost). Lines read with
  low confidence are left out. Lines that stand at the same place in the top or bottom band of most
  pages are the header, the footer and the logo's text, and are left out too. The lines in the top
  band are the title;
* the figures, from the page picture with its text lines masked out: what is left that is not the
  page's background colour and big enough (a chart, a photo, a diagram, a code screenshot) is cut out
  as a figure, with the short labels around it. Its text is the figure's, not the slide's: a code
  screenshot stays a picture, since OCR misreads code. A region at the same place on most pages is
  the logo, and is left out.
"""
from __future__ import annotations

import io
import os
import re
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import pymupdf

from .ocr import MIN_CONFIDENCE, Line, paragraphs
from .schemas import Figure, SlideElement, SlideIR

PAGE_PICTURE = 0.9      # a page with no text and a picture over this share of it is a picture of the slide
PAGE_ZOOM = 1.5         # points to pixels for OCR: 1600 x 900 pictures on a 960 x 540 page, read near their size
EDGE_BAND = 0.15        # the top and bottom bands, where the header, footer and logo stand
RUNNING_SHARE = 0.5     # a line or region at one place on more than this share of the pages repeats
TITLE_BAND = 0.2        # the lines in this top share of the page are the title
MIN_REGION = 0.012      # a figure covers at least this share of the page...
MIN_SIDE_PT = 28        # ...and is at least this many points each way
BACKGROUND_GAP = 40     # a pixel this far from the background colour (0 to 255, any channel) is drawn
LABEL_WORDS = 6         # a line this short touching a figure is its label
GRAPHIC_SHARE = 0.001   # a figure has at least this share of the page drawn besides its text (thin icons, slide 103)
LABEL_GAP_PT = 8        # how close a label stands to its figure
FIGURE_ZOOM = 2.0       # the saved figure pictures, in pixels per point
WORKERS = max(1, min(6, (os.cpu_count() or 2) // 3))
THREADS = 2
# Raise it with every change to what is read from a page: the slides read by an older version are read
# again at their deck's next run (row 321). 1: rows 315 and 316.
VERSION = 1             # OCR threads in each worker: one engine with every core was slower than this


def is_picture_page(page: pymupdf.Page) -> bool:
    """Whether the page has no text and one picture over most of it."""
    if page.get_text().strip():
        return False
    area = page.rect.width * page.rect.height
    return any((pymupdf.Rect(info["bbox"]) & page.rect).get_area() >= PAGE_PICTURE * area
               for info in page.get_image_info())


def mark(pdf_path: Path, slides: list[SlideIR]) -> list[int]:
    """Mark the slides whose page is only a picture (at upload). Returns their numbers."""
    marked = []
    with pymupdf.open(pdf_path) as doc:
        for slide, page in zip(slides, doc):
            if not slide.elements and is_picture_page(page):
                slide.picture_page = True
                marked.append(slide.number)
    return marked


def deck_note(marked: list[int], total: int) -> str:
    """The upload warning for a deck of picture-only pages."""
    share = "Every slide" if len(marked) == total else f"{len(marked)} of {total} slides"
    single = len(marked) == 1 or len(marked) == total     # "Every slide ... is a picture"
    return (f"{share} of this PDF {'is a picture' if single else 'are pictures'} only, with no text "
            "in it. The original PowerPoint, or a PDF saved from PowerPoint, gives the best result. The text "
            "and figures are read from the pictures when the first project of this deck starts, about three "
            "seconds a slide, so check them in the editor.")


# ------------------------------------------------------------------ OCR, in worker processes
_engine = None


def _start_worker() -> None:
    global _engine
    from rapidocr_onnxruntime import RapidOCR
    _engine = RapidOCR(intra_op_num_threads=THREADS)


def _read_page(job: tuple[str, int]) -> list[tuple[str, tuple[float, float, float, float], float]]:
    """(text, box in points, confidence) of every line read on one page."""
    import numpy as np
    path, index = job
    with pymupdf.open(path) as doc:
        pixmap = doc[index].get_pixmap(matrix=pymupdf.Matrix(PAGE_ZOOM, PAGE_ZOOM), alpha=False)
    image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, pixmap.n)
    found, _ = _engine(image, use_cls=False)
    lines = []
    for box, text, confidence in found or []:
        xs, ys = [point[0] for point in box], [point[1] for point in box]
        lines.append((" ".join(str(text).split()), (min(xs) / PAGE_ZOOM, min(ys) / PAGE_ZOOM,
                                                    max(xs) / PAGE_ZOOM, max(ys) / PAGE_ZOOM), float(confidence)))
    return [line for line in lines if line[0]]


# ------------------------------------------------------------------ figures in the page picture
def drawn_mask(page: pymupdf.Page):
    """The pixels of the page (one per point) that are not its background colour."""
    import numpy as np

    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(1, 1), alpha=False)
    image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, pixmap.n)[:, :, :3]
    border = np.concatenate([image[0], image[-1], image[:, 0], image[:, -1]]).astype(np.int16)
    steps, counts = np.unique(border // 8, axis=0, return_counts=True)
    background = border[(border // 8 == steps[counts.argmax()]).all(axis=1)].mean(axis=0)
    return (np.abs(image.astype(np.int16) - background).max(axis=2) > BACKGROUND_GAP).astype(np.uint8)


def regions(page: pymupdf.Page, lines: list[Line], repeated=None) -> list[pymupdf.Rect]:
    """The figures in a picture of a slide, in points: what is drawn on it besides its title and
    paragraphs, and besides what is drawn at the same place on most pages (`repeated`: the logo, the
    bar, the line under the title). On EECE 490 C2 those joined everything on slides 97 and 101 into
    one shape. Short lines stay: a diagram's labels group with its icons (slide 103), and a group
    counts only with enough drawing in it besides text, so a list of short lines is no figure."""
    import cv2
    import numpy as np

    drawn = drawn_mask(page)
    if repeated is not None and repeated.shape == drawn.shape:
        drawn[repeated] = 0
    height, width = drawn.shape
    scale_x, scale_y = width / page.rect.width, height / page.rect.height

    def cells(box: pymupdf.Rect) -> tuple[slice, slice]:
        return (slice(max(0, int(box.y0 * scale_y) - 2), int(box.y1 * scale_y) + 2),
                slice(max(0, int(box.x0 * scale_x) - 2), int(box.x1 * scale_x) + 2))

    graphics = drawn.copy()
    for line in lines:
        graphics[cells(line.box)] = 0
        if line.box.y1 <= TITLE_BAND * page.rect.height or len(line.text.split()) > LABEL_WORDS:
            drawn[cells(line.box)] = 0
    grouped = cv2.morphologyEx(drawn, cv2.MORPH_CLOSE, np.ones((21, 21), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(grouped, connectivity=8)
    page_area = width * height
    found = []
    for index in range(1, count):
        x, y, w, h, _ = stats[index]
        if w * h < MIN_REGION * page_area or min(w / scale_x, h / scale_y) < MIN_SIDE_PT:
            continue
        if w > 0.95 * width and h > 0.95 * height:
            continue                                    # the whole page: a frame, not a figure
        own = graphics[y:y + h, x:x + w]
        if own.sum() < GRAPHIC_SHARE * page_area:
            continue                                    # only text: short lines, no drawing
        # The figure is its drawing; the labels around it join it in _build. Sized by its whole group,
        # it took in the list beside the token chips of slide 104 and cut its lines off.
        ys, xs = np.nonzero(own)
        found.append(pymupdf.Rect((x + xs.min()) / scale_x, (y + ys.min()) / scale_y,
                                  (x + xs.max() + 1) / scale_x, (y + ys.max() + 1) / scale_y))
    return _merged(found)


def _merged(rects: list[pymupdf.Rect], gap: float = 10) -> list[pymupdf.Rect]:
    """Rectangles that overlap or nearly touch, as one."""
    rects = [pymupdf.Rect(rect) for rect in rects]
    joined = True
    while joined:
        joined = False
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                if (rects[i] + (-gap, -gap, gap, gap)).intersects(rects[j]):
                    rects[i] |= rects[j]
                    del rects[j]
                    joined = True
                    break
            if joined:
                break
    return sorted(rects, key=lambda rect: (round(rect.y0 / 20), rect.x0))


def _key(rect: pymupdf.Rect) -> tuple[int, int, int, int]:
    return tuple(round(value / 12) for value in rect)


# ------------------------------------------------------------------ reading
def read(pdf_path: Path, deck_dir: Path, slides: list[SlideIR],
         progress: Callable[[int, int], None] | None = None,
         cancelled: Callable[[], bool] = lambda: False) -> list[int]:
    """Read the text and figures of the picture-only slides not read yet. Returns their numbers."""
    todo = [slide for slide in slides if slide.picture_page and slide.picture_read < VERSION]
    if not todo:
        return []
    found: dict[int, list[Line]] = {}
    # Do not inherit native OCR threads or locks from the parent.
    with ProcessPoolExecutor(min(WORKERS, len(todo)), initializer=_start_worker,
                             mp_context=get_context("spawn")) as pool:
        jobs = {pool.submit(_read_page, (str(pdf_path), slide.number - 1)): slide for slide in todo}
        for done, job in enumerate(_as_completed(jobs), start=1):
            if cancelled():
                pool.shutdown(cancel_futures=True)
                return []
            found[jobs[job].number] = [Line(text=text, box=pymupdf.Rect(box), confidence=confidence)
                                       for text, box, confidence in job.result()]
            if progress:
                progress(done, len(todo))
    with pymupdf.open(pdf_path) as doc:
        pages = {slide.number: doc[slide.number - 1] for slide in todo}
        height = {number: page.rect.height for number, page in pages.items()}
        # Lines at one place in the top or bottom band of most pages: header, footer, logo text, page number.
        def at_edge(line: Line, number: int) -> bool:
            return line.box.y1 <= EDGE_BAND * height[number] or line.box.y0 >= (1 - EDGE_BAND) * height[number]
        edge_keys = Counter(key for number, lines in found.items()
                            for key in {(_text_key(line.text), _key(line.box)[:2]) for line in lines
                                        if at_edge(line, number)})
        need = max(3, RUNNING_SHARE * len(found))
        # The same words in the bands of most pages, wherever they stand: on the cover the logo sits
        # elsewhere, and "AMERICAN UNIVERSITY OF BEIRUT" became slide text (run ebef491c1433, row 316).
        edge_texts = Counter(text for number, lines in found.items()
                             for text in {_text_key(line.text) for line in lines if at_edge(line, number)})
        repeated = _repeated(pages.values(), need)
        drawn = {number: regions(pages[number], lines, repeated) for number, lines in found.items()}
        region_keys = Counter(key for rects in drawn.values() for key in {_key(rect) for rect in rects})
        for slide in todo:
            lines = found.get(slide.number, [])
            page = pages[slide.number]
            lines = [line for line in lines
                     if not (at_edge(line, slide.number)
                             and (edge_keys[(_text_key(line.text), _key(line.box)[:2])] >= need
                                  or edge_texts[_text_key(line.text)] >= need
                                  or re.fullmatch(r"\d{1,3}", line.text)))]
            figures = [rect for rect in drawn[slide.number]
                       if region_keys[_key(rect)] < need or len(found) < 3]
            _build(slide, page, lines, figures, deck_dir)
            slide.picture_read = VERSION
    return [slide.number for slide in todo]


def _repeated(pages, need: float):
    """The pixels drawn at the same place on `need` pages or more: the logo, the bar, the footer."""
    import cv2
    import numpy as np

    total = None
    for page in pages:
        mask = drawn_mask(page)
        if total is None:
            total = mask.astype(np.uint16)
        elif mask.shape == total.shape:
            total += mask
    if total is None or need < 3:
        return None
    return cv2.dilate((total >= need).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)


def _as_completed(jobs):
    from concurrent.futures import as_completed
    return as_completed(jobs)


def _text_key(text: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", "", text.lower()))


def _rows(lines: list[Line]) -> list[Line]:
    """Pieces of one visual line joined left to right, the lines top to bottom, as ocr._reading_order,
    but pieces far apart stay apart: labels side by side in separate cards were joined into one line
    ("Video Data TabularData") and reported lost (EECE 490 C2 slide 4, run ebef491c1433, row 316)."""
    rows: list[list[Line]] = []
    for line in sorted(lines, key=lambda item: ((item.box.y0 + item.box.y1) / 2, item.box.x0)):
        middle = (line.box.y0 + line.box.y1) / 2
        for row in reversed(rows[-4:]):
            last = row[-1]
            if (abs(middle - (last.box.y0 + last.box.y1) / 2) < 0.5 * last.box.height
                    and 0 <= line.box.x0 - last.box.x1 < 2 * last.box.height):
                row.append(line)
                break
        else:
            rows.append([line])
    joined = []
    for row in rows:
        box = pymupdf.Rect(row[0].box)
        for item in row[1:]:
            box |= item.box
        joined.append(Line(text=" ".join(item.text for item in row), box=box,
                           confidence=min(item.confidence for item in row)))
    return sorted(joined, key=lambda line: (round(line.box.y0 / 4), line.box.x0))


def _build(slide: SlideIR, page: pymupdf.Page, lines: list[Line], figures: list[pymupdf.Rect],
           deck_dir: Path) -> None:
    """The slide's title, text and figures from what was read on its picture."""
    # Short lines touching a figure are its labels, and widen it; lines inside it are its own text.
    widened = []
    labels = [line for line in lines if len(line.text.split()) <= LABEL_WORDS
              and line.box.y1 > TITLE_BAND * page.rect.height]
    for rect in figures:
        left = list(labels)
        grown = True
        while grown:                     # a label under a label joins too ("Suitable for ..." under its name)
            grown = False
            for line in list(left):     # each label joins once, so this always ends
                near = rect + (-LABEL_GAP_PT, -LABEL_GAP_PT, LABEL_GAP_PT, LABEL_GAP_PT)
                if near.intersects(line.box):
                    rect = rect | line.box
                    left.remove(line)
                    grown = True
        widened.append(rect)
    figures = _merged(widened, gap=0)
    inside = [line for line in lines
              if any(((line.box.tl + line.box.br) / 2) in rect for rect in figures)]
    text_lines = [line for line in lines if line not in inside and line.confidence >= MIN_CONFIDENCE]
    rows = _rows(text_lines)
    title_rows = [row for row in rows if row.box.y1 <= TITLE_BAND * page.rect.height]
    if not title_rows and not figures and len(rows) <= 3:
        title_rows = rows           # a section slide: a few lines in the middle of the page
    body_rows = [row for row in rows if row not in title_rows]
    slide.elements = []
    if title_rows:
        slide.title = " ".join(row.text for row in title_rows)
        slide.elements.append(SlideElement(id=f"s{slide.number}e1", kind="title", text=slide.title,
                                           from_picture=True))
    found = paragraphs(body_rows)
    if found:
        slide.elements.append(SlideElement(id=f"s{slide.number}e{len(slide.elements) + 1}", kind="text",
                                           text="\n".join(paragraph.text for paragraph in found),
                                           paragraphs=found, from_picture=True))
    slide.figures = []
    for index, rect in enumerate(figures, start=1):
        figure_id = f"s{slide.number}f{index}"
        name = f"figure_{figure_id}.png"
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(FIGURE_ZOOM, FIGURE_ZOOM), clip=rect, alpha=False)
        pixmap.save(deck_dir / name)
        # Its text is not slide text: the figure shows it (drawn diagrams keep theirs in `labels`,
        # which the checks ask for; OCR text of a picture, often code, must not be asked for).
        slide.figures.append(Figure(id=figure_id, file=name, width=pixmap.width, height=pixmap.height,
                                    box=[round(value, 2) for value in rect]))
