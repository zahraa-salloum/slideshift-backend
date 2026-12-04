"""Figures: the pictures, charts and diagrams on a slide.

When a deck is uploaded, every picture on a page is cropped at full quality and saved
next to the deck with an id such as s18f1. The model only lists those ids. Code puts
each picture in the page, decides its size and checks that every figure from the
slides is shown exactly once. The pixels inside a figure are the lecturer's own, so
the color check does not look inside them.

A diagram drawn with PowerPoint shapes (boxes, lines, clouds, small icons and their labels) is
found too (drawn_areas) and cropped the same way. Before, only pictures were figures, so on
CENG415 ch1 25 slides lost their diagram and its labels were left as loose slide text (row 164).
The labels inside it become part of the figure (Figure.labels) and leave the slide text.

With the figure mode setting on "rebuild", a figure the model could read is drawn again
as a diagram (diagrams.py). Its source then carries "diagram", and figure_html shows that
instead of the picture, under the same data-figure id, so the figures check is unchanged.
"""
from __future__ import annotations

import base64
import hashlib
import re
from collections import Counter
from html import escape
from pathlib import Path

import pymupdf

from .schemas import Figure, SlideElement, SlideIR

MIN_SIDE_PT = 40          # smaller pictures are icons or bullets
MIN_AREA = 0.02           # share of the page a picture must cover to count as a figure
MAX_AREA = 0.9            # a picture covering more than this, edge to edge, is a background or a scan
EDGE_PT = 12              # ... edge to edge: this close to all four edges of the page
REPEAT_SHARE = 0.5        # a picture on more than this share of the pages is a logo
MAX_WIDTH_PX = 1400       # figures are saved at most this wide
MIN_SHAPE_PT = 20         # a drawn shape shorter than this on both sides is a bullet mark, not part of a diagram
MIN_STRIP_PT = 20         # a picture this tall or more and STRIP_RATIO times as wide is a line of an equation
STRIP_RATIO = 4
BLANK_SHARE = 0.995       # an area this much in one color shows nothing (it is covered, for example)
CORNER_AREA = 0.1         # a picture in a page corner, touching two edges, smaller than this is decoration
STACKED = 0.5             # pictures overlapping by this share of the smaller one show one picture (row 291)
TRIM_PAD_PX = 6           # margin kept around a picture's content when its empty border is trimmed
MAX_COVERED = 0.5         # a picture with more than this share painted over by later shapes is hidden
SEE_ZOOM = 1.5            # page render used to tell what is really visible
# Diagrams drawn with shapes (drawn_areas).
DRAWN_GAP = 14            # shapes this close (points) belong to one diagram
DRAWN_MIN_SHAPES = 4      # fewer drawn pieces than this is a box or an arrow, not a diagram
DRAWN_MAX_AREA = 0.9      # a diagram may fill the slide, as long as none of the slide's text is inside it
SMALL_DIAGRAM = 0.6       # a bigger one may reach up to the title, which is then left out of it
EDGE_SHARE = 0.15         # the bottom band of the page, where a lone number is the page number
LABEL_LINE_WORDS = 5      # a label has short lines ...
LABEL_WORDS = 12          # ... and few words, unlike a paragraph or a bullet
DRAWN_PX_PER_PT = 2.5     # drawn diagrams are saved this many pixels per point of the slide
BOX_SIDE_PT = 15          # a piece this big both ways can be a box around text...
BOX_TEXT = 0.05           # ...and is one when this share of it is under labels
RULE_PT = 2               # a line this thin...
RULE_SHARE = 0.4          # ...and this share of the page wide, touching no shape, is a rule between parts
HEADER_PAD = 14           # shapes ending this close under the title are the header (its box, its line)
SCAN_AREA = 0.5          # on a slide with no text, a picture this big is the scanned page itself
LOOSE_SHAPES_WARN = 6    # this many shapes that show, outside every figure, is a diagram not cut out (row 310)
_LINK = re.compile(r"\S+://\S+|www\.\S+")
_BULLET_MARKS = set("•◦▪▫■□●○❖➢►➤–—*·")

_SHOWN = re.compile(r'data-figure="([^"]+)"')

FIGURES_NOTE = ('Some slides list figures, for example "[figures] s3f1". Each id stands for a picture, chart or '
                'diagram on that slide. Put every figure id in the "figures" list of the slide or section that '
                'shows its content, for example "figures": ["s3f1"], and use each id once. A program places the '
                'picture, so never describe a figure and never add text about it.')
FIGURES_NOTE_POSITIVE = ('Some slides list figures, for example "[figures] s3f1". Each id stands for a picture, '
                         'chart or diagram on that slide. Put every figure id in the "figures" list of the slide or '
                         'section that shows its content, for example "figures": ["s3f1"], and use each id once. '
                         'A program places the picture, so the id is all the figure needs.')


# -------------------------------------------------------------- at upload
def _is_inside(inner: pymupdf.Rect, outer: pymupdf.Rect) -> bool:
    return (inner.x0 >= outer.x0 - 2 and inner.y0 >= outer.y0 - 2
            and inner.x1 <= outer.x1 + 2 and inner.y1 <= outer.y1 + 2)


def see(page: pymupdf.Page) -> pymupdf.Pixmap:
    """The page as a reader sees it, for blank()."""
    return page.get_pixmap(matrix=pymupdf.Matrix(SEE_ZOOM, SEE_ZOOM), alpha=False)


def blank(seen: pymupdf.Pixmap, rect: pymupdf.Rect, background: tuple | None = None) -> bool:
    """Whether `rect` (page points) shows nothing on the rendered page: one color only, and with
    `background`, that color. A picture or text under a covering shape, as on the earlier steps
    of an animated slide, is blank."""
    area = (rect * pymupdf.Matrix(SEE_ZOOM, SEE_ZOOM)).irect & seen.irect
    if area.is_empty:
        return True
    share, color = seen.color_topusage(area)
    return share >= BLANK_SHARE and (background is None or tuple(color) == tuple(background))


def see_through(page: pymupdf.Page) -> list[pymupdf.Rect]:
    """The boxes of shapes filled with nothing visible (fill opacity 0), such as a text box with no
    fill. Laid over a picture they hide nothing: counted as covers, the charts of EECE 490 C3 slides
    20 and 124 to 126 were taken for hidden pictures and left out (run 186d8aff9725, row 282)."""
    return [pymupdf.Rect(d["rect"]) for d in page.get_drawings()
            if d.get("fill") is not None and (d.get("fill_opacity") is not None and d["fill_opacity"] <= 0.01)]


def _covered(log: list, rect: pymupdf.Rect, see_through: list[pymupdf.Rect] | None = None) -> float:
    """The share of picture `rect` that shapes drawn after it paint over, from the page's drawing
    order (`log` is page.get_bboxlog()). The earlier steps of an animated slide hide pictures
    under boxes like this, and a cover with borders or text on it is not one plain color.
    Shapes in `see_through` (no visible fill) cover nothing."""
    start = next((index for index, (kind, box) in enumerate(log)
                  if kind == "fill-image" and all(abs(a - b) <= 1.5 for a, b in zip(box, rect))), None)
    if start is None:
        return 0.0
    later = [pymupdf.Rect(box) for kind, box in log[start + 1:] if kind in ("fill-path", "fill-image", "fill-shade")
             and not any(all(abs(a - b) <= 1.5 for a, b in zip(box, clear)) for clear in see_through or [])]
    if not later:
        return 0.0
    points = [pymupdf.Point(rect.x0 + (i + 0.5) * rect.width / 24, rect.y0 + (j + 0.5) * rect.height / 8)
              for i in range(24) for j in range(8)]
    return sum(any(point in box for box in later) for point in points) / len(points)


def _strip(rect: pymupdf.Rect) -> bool:
    return rect.height >= MIN_STRIP_PT and rect.width >= STRIP_RATIO * rect.height


def _join_strips(found: list[tuple[int, int, pymupdf.Rect]]) -> list[tuple[int, int, pymupdf.Rect]]:
    """Pieces of one equation line, drawn as pictures side by side, become one area."""
    strips = sorted((item for item in found if _strip(item[2])), key=lambda item: item[2].x0)
    joined: list[tuple[int, int, pymupdf.Rect]] = []
    for xref, width, rect in strips:
        last = joined[-1] if joined else None
        if last:
            shared = min(last[2].y1, rect.y1) - max(last[2].y0, rect.y0)
            if shared >= 0.5 * min(last[2].height, rect.height) and rect.x0 - last[2].x1 <= 2 * rect.height:
                joined[-1] = (last[0], last[1] + width, last[2] | rect)
                continue
        joined.append((xref, width, rect))
    return [item for item in found if not _strip(item[2])] + joined


def _content_key(doc: pymupdf.Document, xref: int) -> str:
    """What a picture shows, as a short hash of its bytes; its id when they can not be read."""
    try:
        return hashlib.md5(doc.xref_stream_raw(xref) or b"", usedforsecurity=False).hexdigest()
    except Exception:  # noqa: BLE001 - a picture that can not be read keeps its own id
        return f"xref{xref}"


def _flat_picture(doc: pymupdf.Document, xref: int) -> bool:
    """Whether a picture shows nothing: its transparency hides almost all of it. The reflections
    PowerPoint draws under the photos of EECE 503P C0 slide 63 are black pictures under a see-through
    mask; cut out, they showed the words and dashes over them as two more figures (run e968b3975bea,
    row 343). A one-colour icon (the black funnel of slide 47) has its shape in its mask, and stays; a
    picture in one plain colour with no mask is still a figure (row 77)."""
    import numpy as np
    try:
        mask = doc.extract_image(xref).get("smask") or 0
        if not mask:
            return False
        alpha = pymupdf.Pixmap(doc, mask)
        return float((np.frombuffer(alpha.samples, np.uint8) > 16).mean()) < 0.01
    except Exception:  # noqa: BLE001 - a picture that can not be read is kept as it was
        return False


def find_areas(doc: pymupdf.Document, bare: set[int] | frozenset[int] = frozenset()
               ) -> list[list[tuple[pymupdf.Rect, int]]]:
    """For each page, the areas of its figures as (rect, picture width in pixels), top to bottom.

    `bare`: the pages (from 0) whose slide has no text of its own. There, a picture filling the page
    is the slide itself, not a background, as long as the page has some text in the PDF (its footer):
    a page with none is a picture of the slide, read by scanned.py. EECE 503P C0 slide 75 is one
    illustration with the course footer over it, and had an empty page (run e968b3975bea, row 337)."""
    placed: list[list[tuple[int, int, pymupdf.Rect]]] = []
    pages_with = Counter()
    # A picture counts as repeated by what it shows, not by its id in the PDF: the textured title
    # font of EENG447 Lecture 3 is one picture stored under two ids, and the one on fewer pages was
    # cut out as a figure ("UES - EFF", row 263).
    content: dict[int, str] = {}
    flat: dict[int, bool] = {}
    for page in doc:
        found = []
        for image in page.get_images(full=True):
            xref, pixel_width = image[0], image[2]
            if xref not in content:
                content[xref] = _content_key(doc, xref)
                flat[xref] = _flat_picture(doc, xref)
            if flat[xref]:
                continue
            for rect in page.get_image_rects(xref):
                found.append((xref, pixel_width, rect & page.rect))
        placed.append(found)
        pages_with.update({content[xref] for xref, _, _ in found})

    areas = []
    for index, (page, found) in enumerate(zip(doc, placed)):
        page_area = page.rect.width * page.rect.height
        whole_slide = index in bare and bool(page.get_text().strip())
        kept: list[tuple[pymupdf.Rect, int]] = []
        seen = background = None
        log = page.get_bboxlog() if found else []
        clear = see_through(page) if found else []
        shown = [item for item in found if _covered(log, item[2], clear) <= MAX_COVERED]
        for xref, pixel_width, rect in _join_strips(shown):
            if rect.is_empty or (rect.width * rect.height > MAX_AREA * page_area and _edge_to_edge(rect, page.rect)
                                 and not whole_slide):
                continue
            if not _strip(rect) and (min(rect.width, rect.height) < MIN_SIDE_PT
                                     or rect.width * rect.height < MIN_AREA * page_area):
                continue
            if doc.page_count >= 3 and pages_with[content[xref]] > REPEAT_SHARE * doc.page_count:
                continue
            # The logo in a corner of a section slide (white on maroon in EECE 490 C3, on 7 slides, so
            # not repeated enough) was the figure of slides 2, 15, 69, 89 and 151 (row 283).
            if _in_corner(rect, page.rect) and rect.width * rect.height < CORNER_AREA * page_area:
                continue
            if seen is None:
                seen = see(page)
                background = seen.color_topusage()[1]
            if blank(seen, rect, background):
                continue
            kept.append((rect, pixel_width))
        # A picture that sits inside a bigger one is part of it.
        kept = [(rect, width) for rect, width in kept
                if not any(other is not rect and _is_inside(rect, other) and other != rect
                           for other, _ in kept)]
        unique: list[tuple[pymupdf.Rect, int]] = []
        for rect, width in kept:
            if not any(rect == other for other, _ in unique):
                unique.append((rect, width))
        areas.append(reading_order(_join_stacked(unique)))
    return areas


def _join_stacked(pictures: list[tuple[pymupdf.Rect, int]]) -> list[tuple[pymupdf.Rect, int]]:
    """Pictures laid mostly over each other are one picture: EECE 490 C3 slide 76 shows one image
    built from three cropped copies, and each was cut out with the whole of it, so the slide showed
    it three times (run af7f3bfb0b28, row 291). Their area together is cut once."""
    joined = list(pictures)
    merged = True
    while merged:
        merged = False
        for i, (rect, width) in enumerate(joined):
            for j in range(i + 1, len(joined)):
                other, other_width = joined[j]
                overlap = rect & other
                smaller = min(rect.width * rect.height, other.width * other.height)
                if not overlap.is_empty and smaller and overlap.width * overlap.height > STACKED * smaller:
                    joined[i] = (rect | other, max(width, other_width))
                    del joined[j]
                    merged = True
                    break
            if merged:
                break
    return joined


def _edge_to_edge(rect: pymupdf.Rect, page: pymupdf.Rect) -> bool:
    """Whether a picture reaches all four edges of the page, as a background or a scan does. The
    infographic of EECE 503P C0 slide 66 covers 91% of the page but starts under the title, and was
    left out as a background: the slide lost its only picture (run 9db95dd785f7, row 329)."""
    return (rect.x0 - page.x0 <= EDGE_PT and rect.y0 - page.y0 <= EDGE_PT
            and page.x1 - rect.x1 <= EDGE_PT and page.y1 - rect.y1 <= EDGE_PT)


def _in_corner(rect: pymupdf.Rect, page: pymupdf.Rect) -> bool:
    """Whether `rect` touches two edges of the page that meet: it sits in a corner."""
    top, bottom = rect.y0 <= page.y0 + 2, rect.y1 >= page.y1 - 2
    left, right = rect.x0 <= page.x0 + 2, rect.x1 >= page.x1 - 2
    return (top or bottom) and (left or right)


def repeated_pictures(doc: pymupdf.Document) -> set[int]:
    """The pictures (by id) whose content is on more than REPEAT_SHARE of the pages: the logo."""
    if doc.page_count < 3:
        return set()
    content: dict[int, str] = {}
    pages_with: Counter = Counter()
    for page in doc:
        keys = set()
        for image in page.get_images(full=True):
            if image[0] not in content:
                content[image[0]] = _content_key(doc, image[0])
            keys.add(content[image[0]])
        pages_with.update(keys)
    return {xref for xref, key in content.items() if pages_with[key] > REPEAT_SHARE * doc.page_count}


def _text_over(page: pymupdf.Page, pictures: list[pymupdf.Rect], title: str) -> list[pymupdf.Rect]:
    """The slide's own text that lies over its pictures: paragraphs, the title, and the header and
    footer. A picture with a white border reaching under the text (EECE 490 C3 slide 8: one picture
    from the title to the bottom, its icons at the foot) was cut with the slide's paragraph in it, so
    the text showed twice (run 186d8aff9725, row 283). Short labels stay: they belong to the figure."""
    title_words = set(_words(title))
    band = EDGE_SHARE * page.rect.height
    found = []
    for rect, text, lines in _text_blocks(page):
        if not any(rect.intersects(picture) for picture in pictures):
            continue
        words = _words(text)
        at_edge = rect.y1 <= page.rect.y0 + band or rect.y0 >= page.rect.y1 - band
        is_title = bool(title_words) and title_words <= set(words)
        if at_edge or is_title or len(words) > LABEL_WORDS or any(len(_words(line)) > LABEL_LINE_WORDS for line in lines):
            found.append(rect)
    return found


def _bands(page: pymupdf.Page, repeated: Counter, pages: int, title: str) -> tuple[float, float]:
    """(bottom of the header band, top of the footer band): the slide master's shapes (the line under
    the title) and the title in the top EDGE_SHARE of the page, and the footer text at the bottom. A
    picture reaching into them is cut at their edge (row 283)."""
    band = EDGE_SHARE * page.rect.height
    top, bottom = page.rect.y0, page.rect.y1
    for drawing in page.get_drawings():
        rect = drawing["rect"]
        # The master's empty text boxes (the footer and page number placeholders, fill opacity 0) are
        # not seen: they cut the foot off most pictures of EECE 490 C3 (run af7f3bfb0b28, row 291).
        if not _visible(drawing):
            continue
        if pages >= 3 and repeated[_key(rect)] > REPEAT_SHARE * pages and rect.height < band:
            if rect.y1 <= page.rect.y0 + band:
                top = max(top, rect.y1)
            elif rect.y0 >= page.rect.y1 - band:
                bottom = min(bottom, rect.y0)
    title_words = set(_words(title))
    for rect, text, _ in _text_blocks(page):
        if rect.y1 <= page.rect.y0 + band and title_words and title_words <= set(_words(text)):
            top = max(top, rect.y1)
    # The footer text is not a band: over a picture it is cleared (_text_over), and a picture whose
    # labels reach down beside it kept them only above it (row 291).
    return top, bottom


def _visible(drawing: dict) -> bool:
    """Whether a drawn shape shows: a fill or a line that is not fully transparent."""
    filled = drawing.get("fill") is not None and drawing.get("fill_opacity", 1) != 0
    stroked = drawing.get("color") is not None and drawing.get("stroke_opacity", 1) != 0
    return filled or stroked


def _inside_bands(rect: pymupdf.Rect, top: float, bottom: float) -> pymupdf.Rect:
    cut = pymupdf.Rect(rect.x0, max(rect.y0, top + 1), rect.x1, min(rect.y1, bottom - 1))
    return cut if cut.height >= 0.6 * rect.height else rect


def _blank_pictures(page: pymupdf.Page, xrefs: set[int]) -> None:
    """Blank the pixels of these pictures (the logo) on the page in memory, so no crop shows them.

    Blanking a box blanks every picture under it, so a repeated picture covering most of the page (the
    slide master's background, taken off by _hide_backgrounds) is not blanked: its box blanked the
    Go-back-N picture of CENG415 ch3 slide 39, cut out black (found re-reading older decks, row 345)."""
    page_area = page.rect.width * page.rect.height
    boxes = [rect for image in page.get_images(full=True) if image[0] in xrefs
             for rect in page.get_image_rects(image[0]) if (rect & page.rect).get_area() < 0.5 * page_area]
    if not boxes:
        return
    for box in boxes:
        page.add_redact_annot(box, fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_NONE)


def trim_png(png: bytes) -> tuple[bytes, int, int]:
    """A generated picture without its empty border, and its new size. The image models leave wide white
    margins, so the picture was drawn small in its place (Razan, 4 December 2026, row 478)."""
    from PIL import Image
    import io
    image = Image.open(io.BytesIO(png)).convert("RGB")
    pixmap = pymupdf.Pixmap(pymupdf.csRGB, image.width, image.height, image.tobytes(), False)
    data, width, height, box = _trimmed(pixmap)
    if (box[2] - box[0]) * (box[3] - box[1]) > 0.97 * image.width * image.height:
        return png, image.width, image.height          # nothing worth trimming: the picture as it came
    return data, width, height


def _trimmed(pixmap: pymupdf.Pixmap) -> tuple[bytes, int, int, tuple[int, int, int, int]]:
    """The picture as PNG without its empty border (the color of its corners), and the kept box in
    pixels (left, top, right, bottom). Clearing the slide's text from a picture's area leaves white."""
    from PIL import Image, ImageChops
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    corners = [image.getpixel(xy) for xy in ((0, 0), (image.width - 1, 0), (0, image.height - 1),
                                             (image.width - 1, image.height - 1))]
    background = max(set(corners), key=corners.count)
    diff = ImageChops.difference(image, Image.new("RGB", image.size, background)).convert("L")
    box = diff.point(lambda value: 255 if value > 16 else 0).getbbox()
    if not box:
        box = (0, 0, image.width, image.height)
    box = (max(0, box[0] - TRIM_PAD_PX), max(0, box[1] - TRIM_PAD_PX),
           min(image.width, box[2] + TRIM_PAD_PX), min(image.height, box[3] + TRIM_PAD_PX))
    kept = image.crop(box)
    import io
    buffer = io.BytesIO()
    kept.save(buffer, format="PNG")
    return buffer.getvalue(), kept.width, kept.height, box


def reading_order(pictures: list[tuple]) -> list[tuple]:
    """(rect, ...) tuples in reading order: row by row, each row left to right. Pictures whose heights
    overlap by at least half of the smaller one are one row, so a picture that starts a few points
    higher does not come first (run 58417a618495, slide 4: the right figure of each row starts 10 pt
    higher than the left one, so every row was numbered right to left)."""
    rows: list[list[tuple]] = []
    for picture in sorted(pictures, key=lambda item: item[0].y0):
        rect = picture[0]
        row = rows[-1] if rows else None
        if row is not None:
            top, bottom = min(other[0].y0 for other in row), max(other[0].y1 for other in row)
            overlap = min(bottom, rect.y1) - max(top, rect.y0)
            if overlap >= 0.5 * min(rect.height, max(other[0].height for other in row)):
                row.append(picture)
                continue
        rows.append([picture])
    return [picture for row in rows for picture in sorted(row, key=lambda item: item[0].x0)]


def count_shapes(page: pymupdf.Page) -> int:
    """The lines and shapes drawn on the page, leaving out bullet marks and full page backgrounds.

    A diagram built from PowerPoint shapes, or a table drawn with lines, gives a high count.
    A slide whose charts are pictures gives none.
    """
    page_area = page.rect.width * page.rect.height
    count = 0
    for drawing in page.get_drawings():
        rect = drawing["rect"]
        if max(rect.width, rect.height) >= MIN_SHAPE_PT and rect.width * rect.height < MAX_AREA * page_area:
            count += 1
    return count


def _key(rect: pymupdf.Rect) -> tuple:
    return tuple(round(value) for value in rect)


def repeated_drawings(doc: pymupdf.Document) -> Counter:
    """How many pages each drawn shape or picture (by its rounded box) is on. One on most pages is the
    slide master's (a line under the title, a frame, the logo), not part of a diagram."""
    pages: Counter = Counter()
    for page in doc:
        boxes = {_key(drawing["rect"]) for drawing in page.get_drawings()}
        for image in page.get_images(full=True):
            boxes |= {_key(rect) for rect in page.get_image_rects(image[0])}
        pages.update(boxes)
    return pages


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


def _text_blocks(page: pymupdf.Page) -> list[tuple[pymupdf.Rect, str, list[str]]]:
    """The text blocks of the page as (box, text, lines)."""
    found = []
    for block in page.get_text("dict")["blocks"]:
        lines = [" ".join(span["text"] for span in line["spans"]).strip() for line in block.get("lines", [])]
        lines = [line for line in lines if line]
        if lines:
            found.append((pymupdf.Rect(block["bbox"]), " ".join(lines), lines))
    return found


def _is_label(text: str, lines: list[str], title_words: set[str]) -> bool:
    """A short text that can sit in a diagram: not a bullet, not the title, not a paragraph.
    Bullets are recognised by their mark, which PowerPoint fonts often draw as a private use
    character (U+F076, U+F0A7)."""
    # "* = "any"" explains the star of the labels "SP: *" beside it: a mark before words is a bullet,
    # a star before "=" is not (CENG415 ch3 slide 14, row 202).
    starred = re.match(r"\*\s*=", text)
    if (text[0] in _BULLET_MARKS and not starred) or any(0xE000 <= ord(char) <= 0xF8FF or char in "•▪❖➢►" for char in text):
        return False
    words = _words(text)
    # Signs alone belong to a drawing: the "+ + +" between the icons of EECE 503P C0 slide 24 crossed
    # its whole diagram as slide text, so it was never cut out (row 341).
    if not words and re.fullmatch(r"[+=×÷→←↑↓⇒⇐<>*·\s]+", text):
        return True
    if not words or (title_words and set(words) >= title_words):
        return False
    # A link counts as one word: "Get http://www.awl.com/kurose-ross" is a two word label (slide 11).
    lines = [_LINK.sub("link", line) for line in lines]
    return _label_words(_LINK.sub("link", text)) <= LABEL_WORDS and all(_label_words(line) <= LABEL_LINE_WORDS
                                                                        for line in lines)


def _label_words(text: str) -> int:
    """The words of a label, as a reader counts them: a name of code is one word ("make_pkt"), and a
    letter or digit alone is a symbol ("t = L / R"), not a word. Counted as letters split at every
    "_", "sndpkt = make_pkt(0, data, checksum)" on the state diagram of CENG415 ch3 slide 28 had 6
    words and the diagram was refused (row 207)."""
    return sum(1 for word in re.findall(r"\w+", text) if len(word) > 1)


def label_box(element: SlideElement) -> bool:
    """Whether a text box of the slide can be a diagram's labels: no bullets, few words."""
    paragraphs = element.paragraphs or []
    return (element.kind == "text" and not any(paragraph.bullet for paragraph in paragraphs)
            and len(_words(element.text)) <= 2 * LABEL_WORDS)


def _body_text(letters: str, elements: list[SlideElement] | None) -> bool:
    """Whether a short line of the PDF is a piece of the slide's own text (a wrapped line of a bullet or
    of a paragraph) rather than a label. The PDF breaks "Tier-1 ISPs & Content Distributors,
    interconnect ..." into short lines, which look like labels (slide 29)."""
    if not elements or not letters:
        return False
    # A cell of the slide's table is its text too. The cells of EECE 503P C0 slide 25 ("Cry", "Paris",
    # "n!") are short, so they were labels, the table's drawn lines a diagram, and the table showed
    # twice: as a table and as its picture (run 9db95dd785f7, row 335).
    if any(letters in "".join(_words(element.text)) for element in elements if element.kind == "table"):
        return True
    texts = [element for element in elements if element.kind == "text"]
    boxes = ["".join(_words(element.text)) for element in texts]
    labels = [box for box, element in zip(boxes, texts) if label_box(element)]
    if any(letters in box for box in labels):
        return False
    # The PDF may join two labels side by side into one line ("100 km 100 km" on slide 37).
    rest = letters
    for box in sorted(labels, key=len, reverse=True):
        while box and box in rest:
            rest = rest.replace(box, "", 1)
    return bool(rest) and any(letters in box for box in boxes)


def _group(rects: list[pymupdf.Rect], gap: float) -> list[tuple[pymupdf.Rect, int]]:
    """Rects whose boxes, grown by `gap`, touch, joined into (box, how many rects)."""
    groups = [(pymupdf.Rect(rect), 1) for rect in rects]
    changed = True
    while changed:
        changed = False
        merged: list[tuple[pymupdf.Rect, int]] = []
        for rect, count in groups:
            for index, (other, total) in enumerate(merged):
                if (pymupdf.Rect(other) + (-gap, -gap, gap, gap)).intersects(rect):
                    merged[index] = (other | rect, total + count)
                    changed = True
                    break
            else:
                merged.append((rect, count))
        groups = merged
    return groups


def _shape_rects(page: pymupdf.Page, repeated: Counter, pages: int) -> list[pymupdf.Rect]:
    """The pieces a drawn diagram is made of: shapes and small pictures (icons). Left out: page
    backgrounds, the slide master's shapes, and pictures at the page edge (a logo, a background)."""
    page_area = page.rect.width * page.rect.height
    found = []
    for drawing in page.get_drawings():
        rect = pymupdf.Rect(drawing["rect"])
        if rect.width < 0.5 and rect.height < 0.5:
            continue
        # Looked up by the shape's own box: the padded box below rounds differently, so the header band
        # of EECE 490 C3 (frame, line under the title, logo) was never counted as repeated (row 267).
        if pages >= 3 and repeated[_key(rect)] > REPEAT_SHARE * pages:
            continue
        # A straight line has a box with no height (or width), which touches nothing: give it 1 pt.
        rect = pymupdf.Rect(rect.x0 - 0.5, rect.y0 - 0.5, rect.x1 + 0.5, rect.y1 + 0.5) & page.rect
        if rect.width * rect.height > 0.5 * page_area:
            continue
        found.append(rect)
    for image in page.get_images(full=True):
        for rect in page.get_image_rects(image[0]):
            if pages >= 3 and repeated[_key(rect)] > REPEAT_SHARE * pages:
                continue                                    # the logo of the slide master (row 267)
            rect = rect & page.rect
            at_edge = rect.x0 <= 2 or rect.y0 <= 2 or rect.x1 >= page.rect.x1 - 2 or rect.y1 >= page.rect.y1 - 2
            if not rect.is_empty and rect.width * rect.height < 0.3 * page_area and not at_edge:
                found.append(rect)
    return found


def running_texts(doc: pymupdf.Document) -> set[str]:
    """The deck's running header and footer texts (ingest.running_key), from the top and bottom bands
    of its pages."""
    from .ingest import find_running, running_key

    edges = []
    for page in doc:
        band = EDGE_SHARE * page.rect.height
        edges.append({running_key(text) for rect, text, _ in _text_blocks(page)
                      if rect.y1 <= page.rect.y0 + band or rect.y0 >= page.rect.y1 - band})
    return find_running(edges)


def _is_running_text(page: pymupdf.Page, rect: pymupdf.Rect, text: str, running: set[str]) -> bool:
    from .ingest import is_running, running_key

    band = EDGE_SHARE * page.rect.height
    at_edge = rect.y1 <= page.rect.y0 + band or rect.y0 >= page.rect.y1 - band
    return bool(running) and at_edge and is_running(running_key(text), running)


def drawn_areas(page: pymupdf.Page, repeated: Counter, pages: int, title: str = "",
                elements: list[SlideElement] | None = None, running: set[str] | None = None
                ) -> list[tuple[pymupdf.Rect, list[str], list[pymupdf.Rect]]]:
    """The diagrams drawn with shapes on a page, as (box, label texts inside it, boxes of the other
    text lines inside it, which are cleared from the crop).

    Shapes close together form one diagram. Short texts touching it (labels such as "router" or
    "Tier 1 ISP") join it, but a label never joins another label, so the wrapped lines of a bullet
    can not chain the diagram into the slide's text. A diagram is kept only when it is big enough
    and covers no other text of the slide: a bullet, a paragraph or the title inside it means the
    shapes are mixed with the slide's text, and cutting them out would take the text with them.
    """
    page_area = page.rect.width * page.rect.height
    title_words = set(_words(title))
    blocks = _text_blocks(page)
    # A page number in the corner is neither a label nor the slide's text: it is cleared from the crop.
    bottom = page.rect.y1 - EDGE_SHARE * page.rect.height
    blocks = [block for block in blocks if not (re.fullmatch(r"\d{1,3}", block[1]) and block[0].y0 >= bottom)]
    # The deck's footer is no label: "EECE 490: Introduction to ML" joined the diagram of C3 slide
    # 116 and was cut out with it (run af7f3bfb0b28, row 293).
    blocks = [block for block in blocks if not _is_running_text(page, block[0], block[1], running or set())]
    # Only the highest text with the title's words is the title. The "socket" label inside the diagram
    # of CENG415 ch2 slide 14, titled "Socket", was taken for the title too, so the diagram seemed to
    # cover the slide's text and was never cut out (run 8bafe4764f57, row 192).
    titles = [rect.y0 for rect, text, _ in blocks if title_words and set(_words(text)) >= title_words]
    is_label = [_is_label(text, lines, title_words if titles and rect.y0 == min(titles) else set())
                and not _body_text("".join(_words(text)), elements)
                for rect, text, lines in blocks]
    labels = [(rect, text) for (rect, text, _), label in zip(blocks, is_label) if label]
    others = [rect for (rect, _, _), label in zip(blocks, is_label)
              if not label and rect.width * rect.height < 0.9 * page_area]
    # Small groups (one arrow, a lone line) are kept until the labels have joined: "Get http://..."
    # and the time arrow link the parts of the diagram on slide 11 (row 169). The size rule is applied
    # to the joined diagram. A label joins every group it touches, so it can link two of them.
    # The title's box and the line under it are the header, never part of a diagram. Drawn a little
    # differently on each slide, they are not repeated shapes, and a heading box 2 pt under the line
    # chained the whole slide into one group, so no diagram of EECE 503P C0 slides 22 and 24 was cut
    # out (run e968b3975bea, row 341). The title is the highest text in the top band.
    band = page.rect.y0 + EDGE_SHARE * page.rect.height
    heads = [rect for rect, text, _ in blocks
             if title_words and set(_words(text)) >= title_words and rect.y0 < band and rect.y1 <= 2 * band]
    header = max(head.y1 for head in heads) + HEADER_PAD if heads else page.rect.y0
    shapes = [rect for rect in _shape_rects(page, repeated, pages) if rect.y1 > header]
    # Neither is a piece of a diagram, and each chained the parts around it into one group that held
    # the slide's text (row 341): a long rule touching no other shape, as the line between "Software
    # 2.0" and "Software 3.0" on slide 24 (a chart's axis touches its bars and ticks), and the box
    # behind a paragraph of the slide, as "Examples: electricity, ..." under the pictures of slide 22.
    def rule(rect: pymupdf.Rect) -> bool:
        return (min(rect.width, rect.height) <= RULE_PT and max(rect.width, rect.height) >= RULE_SHARE * page.rect.width
                and not any(other is not rect and (other + (-2, -2, 2, 2)).intersects(rect) for other in shapes))

    def frame(rect: pymupdf.Rect) -> bool:
        return any(_is_inside(other, rect) for other in others)

    kept = [rect for rect in shapes if not rule(rect) and not frame(rect)]
    groups = [[rect, count] for rect, count in _group(kept, DRAWN_GAP)]
    for rect, _ in labels:
        for group in groups:
            if (pymupdf.Rect(group[0]) + (-DRAWN_GAP, -DRAWN_GAP, DRAWN_GAP, DRAWN_GAP)).intersects(rect):
                group[0] = group[0] | rect
    def crosses(box: pymupdf.Rect) -> bool:
        return any((other & box).get_area() > 0.3 * other.get_area() for other in others)

    def count_in(area: pymupdf.Rect) -> int:
        return sum(count for rect, count in groups if _is_inside(rect, area))

    candidates = []
    for area, _ in _group([group[0] for group in groups], 0):
        parts = [group[0] for group in groups if _is_inside(group[0], area)]
        # A legend between two diagrams joins them, and the joined box may take in the slide's text: the
        # stacks of hosts and the frames of text above them on CENG415 ch3 slide 8 met at "= process =
        # socket" (row 202). The parts that hold the slide's text are then left out, and the rest joined.
        clear = [part for part in parts if not crosses(part)]
        if crosses(area) and 0 < len(clear) < len(parts):
            candidates += [(joined, count_in(joined)) for joined, _ in _group(clear, 0)]
        else:
            candidates.append((area, count_in(area)))
    found = []
    for area, count in candidates:
        share = area.width * area.height / page_area
        if crosses(area) or share > SMALL_DIAGRAM:
            area = _below_heading(area, others)
            share = area.width * area.height / page_area
        if count < DRAWN_MIN_SHAPES or share < MIN_AREA or min(area.width, area.height) < MIN_SIDE_PT:
            continue
        crossed = crosses(area)
        # Big diagrams are kept when no text of the slide is inside them: the whole slide of
        # CENG415 ch1 slide 48 (Encapsulation) is one diagram, refused for its size, and the model
        # wrote its 57 labels as a list (row 179).
        if crossed or share > DRAWN_MAX_AREA:
            continue
        # Text laid out in boxes is the slide's text, not a diagram: every shape a box around a label,
        # nothing joining them (a line, an arrow, a picture). The chapter outline in eight boxes of EECE
        # 503P C0 slide 9 and the seven capability boxes of slide 44 stay text (row 341).
        # An icon in a box's corner is part of that box (the globe on a card of slide 43).
        inside = [rect for rect in kept if _is_inside(rect, area)]
        boxes = [rect for rect in inside if min(rect.width, rect.height) >= BOX_SIDE_PT
                 and sum((label & rect).get_area() for label, _ in labels) >= BOX_TEXT * rect.get_area()]
        if boxes and all(any(_is_inside(rect, box) for box in boxes) for rect in inside):
            continue
        # The crop's edge would cut through a label. Other text it reaches is cleared from the crop
        # (_strays), as half of "d_prop = d/s" under an arrow on slide 36 would be.
        if any(0.15 * rect.get_area() < (rect & area).get_area() < 0.6 * rect.get_area() for rect, _ in labels):
            continue
        inside = [(rect, text) for rect, text in labels if (rect & area).get_area() >= 0.6 * rect.get_area()]
        found.append((area, [text for _, text in inside], _strays(page, area, [rect for rect, _ in inside])))
    return found


# Equations from Equation Editor 3 (and old MathType) are text in the PDF: numbers and letters, with
# brackets built from pieces of the Symbol font (private use characters U+F0E6 to U+F0FB, or the
# Unicode bracket pieces). ch02 slide 28 (Hill cipher) showed its matrices as 40 loose lines (row 270).
_BRACKET_PIECES = {chr(code) for code in range(0xF0E6, 0xF0FC)} | set("⎛⎜⎝⎞⎟⎠⎡⎢⎣⎤⎥⎦⎧⎨⎩⎪⎫⎬⎭")
# A number, a one-letter name (with a power, as "K⁻¹"), "mod", or signs: "paymoremoney" is not.
_MATH_TOKEN = re.compile(r"[=+\-−×·*/()]*(?:\d+|[A-Za-z][⁰¹²³⁴⁵⁶⁷⁸⁹⁻]*|mod|det)?[=+\-−×·*/()]*")
EQUATION_GAP = 14          # pieces of one equation this close (points) belong together
EQUATION_ROW_GAP = 40      # parts of one equation side by side on a row this close are one figure
EQUATION_BRACKETS = 4      # at least this many bracket pieces: two brackets of one matrix or vector
EQUATION_PIECE_CHARS = 40  # a piece of an equation is short


def _math_piece(text: str) -> bool:
    """Whether a text span can be a piece of an equation: bracket pieces, numbers, one-letter names."""
    words = text.split()
    return bool(words) and len(text) <= EQUATION_PIECE_CHARS and all(
        all(char in _BRACKET_PIECES for char in word) or _MATH_TOKEN.fullmatch(word) for word in words)


def bracket_equations(page: pymupdf.Page) -> list[tuple[pymupdf.Rect, list[str], list[pymupdf.Rect]]]:
    """Equations whose matrices or vectors are written with bracket pieces of the Symbol font, as
    (box, their texts, boxes of other text the box reaches, which are cleared from the crop)."""
    spans = [(pymupdf.Rect(span["bbox"]), span["text"].strip())
             for block in page.get_text("dict")["blocks"] if block.get("type") == 0
             for line in block["lines"] for span in line["spans"] if span["text"].strip()]
    if sum(1 for _, text in spans if any(char in _BRACKET_PIECES for char in text)) < EQUATION_BRACKETS:
        return []
    pieces = [(rect, text) for rect, text in spans if _math_piece(text)]
    found = []
    for area, _ in _group([rect for rect, _ in pieces], EQUATION_GAP):
        inside = [(rect, text) for rect, text in pieces if _is_inside(rect, area)]
        if sum(1 for _, text in inside if any(char in _BRACKET_PIECES for char in text)) < EQUATION_BRACKETS:
            continue
        labels = [text for _, text in inside if not all(char in _BRACKET_PIECES or char.isspace() for char in text)]
        found.append([area, labels])
    # The parts of one equation on one row ("[C] = [K][P] mod 26") are one figure, though the gap
    # between them is wider than between the pieces of a matrix.
    joined = True
    while joined:
        joined = False
        for one in found:
            for other in found:
                rows = min(one[0].y1, other[0].y1) - max(one[0].y0, other[0].y0)
                gap = max(one[0].x0, other[0].x0) - min(one[0].x1, other[0].x1)
                if one is not other and rows > 0.5 * min(one[0].height, other[0].height)                         and gap <= EQUATION_ROW_GAP:
                    one[0] = one[0] | other[0]
                    one[1] += other[1]
                    found.remove(other)
                    joined = True
                    break
            if joined:
                break
    return [(area + (-2, -2, 2, 2), labels,
             [rect for rect, text in spans if not _math_piece(text) and (rect & area).get_area() > 0])
            for area, labels in found]


def _strays(page: pymupdf.Page, area: pymupdf.Rect, labels: list[pymupdf.Rect]) -> list[pymupdf.Rect]:
    """The lines of text in `area` that are not its labels: the edge of a bullet beside the diagram
    ("rn):" of "(our concern):" on slide 15, "kets queue, wait for turn" on slide 34) or the page
    number in its corner. They are removed from the crop (row 180)."""
    bottom = page.rect.y1 - EDGE_SHARE * page.rect.height
    found = []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = "".join(span["text"] for span in line["spans"]).strip()
            rect = pymupdf.Rect(line["bbox"])
            if not text or not rect.intersects(area):
                continue
            page_number = re.fullmatch(r"\d{1,3}", text) is not None and rect.y0 >= bottom
            if page_number or not any((rect & label).get_area() >= 0.6 * rect.get_area() for label in labels):
                # Stop where a label starts, so its letters stay ("packet being transmitted" begins
                # under the end of "packets queue, wait for turn" on slide 34).
                for label in labels:
                    if rect.intersects(label):
                        if label.x0 > rect.x0:
                            rect.x1 = min(rect.x1, label.x0)
                        else:
                            rect.x0 = max(rect.x0, label.x1)
                if rect.width > 1:
                    found.append(rect)
    return found


def _below_heading(area: pymupdf.Rect, others: list[pymupdf.Rect]) -> pymupdf.Rect:
    """`area` without the text at its top: a diagram that fills the slide also reaches up to the
    title. Text in the top quarter of the area is left out by starting the area under it."""
    top = [other for other in others if (other & area).get_area() > 0
           and other.y1 <= area.y0 + 0.25 * area.height]
    if not top:
        return area
    return pymupdf.Rect(area.x0, max(other.y1 for other in top) + 2, area.x1, area.y1)


def _use_up(labels: list[list[str | None]], letters: str) -> bool:
    """Find `letters` as whole words next to each other in one of the labels and mark those words
    used. "rsbitssec" is found in ["r", "s", "bits", "sec"]; "a" is not found in ["packet", ...].
    A label that is exactly these letters is used first, so the "ISP" line of a "Tier 2 / ISP" box
    does not take the "ISP" out of a "Tier 1 ISP" label (slide 30)."""
    for words in labels:
        if None not in words and "".join(words) == letters:     # type: ignore[arg-type]
            words[:] = [None] * len(words)
            return True
    for words in labels:
        for start in range(len(words)):
            joined = ""
            for end in range(start, len(words)):
                word = words[end]
                if word is None:
                    break
                joined += word
                if joined == letters:
                    words[start:end + 1] = [None] * (end + 1 - start)
                    return True
                if not letters.startswith(joined):
                    break
    # Across labels that follow each other: the PDF may cut one text box in two, "HTTP request msg
    # If-modified-since:" and "<date>" on CENG415 ch2 slide 36 (run 8bafe4764f57, row 192).
    flat = [(words, at) for words in labels for at in range(len(words))]
    for start in range(len(flat)):
        joined = ""
        for end in range(start, len(flat)):
            words, at = flat[end]
            if words[at] is None:
                break
            joined += words[at]       # type: ignore[operator]
            if joined == letters:
                for words, at in flat[start:end + 1]:
                    words[at] = None
                return True
            if not letters.startswith(joined):
                break
    return False


def take_labels(slide: SlideIR, labels: list[str]) -> list[str]:
    """take_all_labels() for a slide with one drawn diagram."""
    return take_all_labels(slide, [labels])[0]


def take_all_labels(slide: SlideIR, diagrams: list[list[str]]) -> list[list[str]]:
    """Move the slide texts that are labels of the slide's drawn diagrams out of the slide's text.
    `diagrams` holds the label texts the PDF shows inside each diagram. Returns, per diagram, the
    slide texts it took.

    A text box that is not a bullet goes into a diagram when every paragraph of it is found in that
    diagram's labels, by letters, not words, because the PDF writes "Rs bits/sec" as "R s bits/sec".
    A box goes whole or not at all ("Tier-1 ISPs &" is the first line of a caption whose rest is not
    in the diagram, slide 29), and each label is used once, so the same words elsewhere on the slide
    ("ticket" beside the diagram of slide 46) stay slide text. All the diagrams of a slide share out
    the boxes together, biggest box first: one at a time, the right diagram of slide 46 used up the
    "airplane routing" line of the left one's box, and that whole box stayed slide text (row 168)."""
    remaining: list[list[list[str | None]]] = [[list(_words(label)) for label in labels] for labels in diagrams]
    boxes = sorted(((len(_words(element.text)), index) for index, element in enumerate(slide.elements)
                    if label_box(element)), reverse=True)
    taken: list[list[str]] = [[] for _ in diagrams]
    gone: set[int] = set()
    for _, index in boxes:
        element = slide.elements[index]
        texts = [paragraph.text for paragraph in element.paragraphs] if element.paragraphs else [element.text]
        letters = sorted(("".join(_words(text)) for text in texts), key=len, reverse=True)
        if not all(letters):
            continue
        whole = "".join(_words(" ".join(texts)))
        for at, labels in enumerate(remaining):
            # The box as one run of words first: its lines one by one, "DNS servers" of "poly.edu / DNS
            # servers" was found in the label "Root DNS Servers" and used it up, so the root and top level
            # labels of CENG415 ch2 slide 56 stayed slide text the model was asked to write (row 192).
            trial = [list(words) for words in labels]
            if _use_up(trial, whole):
                remaining[at] = trial
                taken[at] += texts
                gone.add(index)
                break
            trial = [list(words) for words in labels]
            if all(_use_up(trial, part) for part in letters):
                remaining[at] = trial
                taken[at] += texts
                gone.add(index)
                break
    if gone:
        slide.elements = [element for index, element in enumerate(slide.elements) if index not in gone]
        for position, element in enumerate(slide.elements, start=1):
            element.id = f"s{slide.number}e{position}"
    return taken


def _clear_crossing(page: pymupdf.Page, pictures: list[pymupdf.Rect], diagrams: list[pymupdf.Rect]) -> None:
    """Remove from the page in memory the text and drawn shapes that cross the edge of a picture: they
    stand beside it, not on it. The funnel of EECE 503P C0 slide 47 reaches over the top of the dashed
    boxes under it, and its crop showed their dashes and half words, "sents" and "Mak" (run
    e968b3975bea, row 338). What lies inside a picture stays (its labels, an arrow on it), so does a
    frame around it, and so does anything in a drawn diagram of the page, which is cut out as it is."""
    def crosses(rect: pymupdf.Rect, crops: list[pymupdf.Rect]) -> bool:
        return any(rect.intersects(crop) and not _is_inside(rect, crop) and not _is_inside(crop, rect) for crop in crops)

    def in_diagram(rect: pymupdf.Rect) -> bool:
        return any(rect.intersects(diagram) for diagram in diagrams)

    # Text crossing the edge of any crop goes, a diagram's too: its labels never cross it (drawn_areas
    # refuses such a crop), and the line above the pictures of slide 78 was cut to "e is new category".
    texts = [rect for rect, _, _ in _text_blocks(page) if crosses(rect, pictures + diagrams)]
    # Only shapes smaller than the picture: clearing a panel behind several pictures would clear all in it.
    smallest = min(picture.get_area() for picture in pictures)
    shapes = [rect for rect in (pymupdf.Rect(drawing["rect"]) for drawing in page.get_drawings())
              if crosses(rect, pictures) and not in_diagram(rect) and rect.get_area() < 0.5 * smallest]
    # Shapes and text in two passes: with a text box first in one pass, PyMuPDF kept the shape.
    for boxes, graphics, text in ((shapes, pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED, pymupdf.PDF_REDACT_TEXT_NONE),
                                  (texts, pymupdf.PDF_REDACT_LINE_ART_NONE, pymupdf.PDF_REDACT_TEXT_REMOVE)):
        if not boxes:
            continue
        for box in boxes:
            page.add_redact_annot(box + (-1, -1, 1, 1), fill=False)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=graphics, text=text)


def _clear_text(page: pymupdf.Page, boxes: list[pymupdf.Rect]) -> None:
    """Remove the text in `boxes` from the page in memory, leaving its shapes and pictures, so the
    crops show no piece of the slide's own text. The file on disk is not changed."""
    if not boxes:
        return
    for box in boxes:
        page.add_redact_annot(box + (0, 1, 0, -1), fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)


COVER_WORDS = 20          # a first slide with no bullets and at most this many words is the deck's cover


def is_cover(slide: SlideIR) -> bool:
    """Whether the deck's first slide is a cover: a title and a few words (course, chapter, lecturer),
    no bullets. A deck can also start straight with content, whose figures are needed."""
    texts = [element for element in slide.elements if element.kind != "notes"]
    words = sum(len(_words(element.text)) for element in texts)
    bullets = any(paragraph.bullet for element in texts for paragraph in element.paragraphs)
    return words <= COVER_WORDS and not bullets and not any(element.kind == "table" for element in texts)


def loose_shapes(page: pymupdf.Page, areas: list[pymupdf.Rect], repeated: Counter | None = None,
                 pages: int = 0) -> int:
    """count_shapes() of the shapes outside every figure: a drawn diagram that was not cut out. Only
    shapes that show count: EECE 490 C1 slides 50 to 54 (photos and a paragraph) were "a diagram that
    could not be cut out" for the master's empty text boxes, the white box behind each line of text
    and the bar and line on every slide (run 602a8a585acf, row 310)."""
    page_area = page.rect.width * page.rect.height
    count = 0
    for drawing in page.get_drawings():
        rect = drawing["rect"]
        if max(rect.width, rect.height) >= MIN_SHAPE_PT and rect.width * rect.height < MAX_AREA * page_area \
                and not any(_is_inside(rect, area) for area in areas) and _visible(drawing) \
                and not _white_box(drawing) \
                and not (repeated is not None and pages >= 3 and repeated[_key(rect)] > REPEAT_SHARE * pages):
            count += 1
    return count


def _white_box(drawing: dict) -> bool:
    """A white fill with no line: on a white slide it is not seen."""
    fill = drawing.get("fill")
    stroked = drawing.get("color") is not None and drawing.get("stroke_opacity", 1) != 0
    return not stroked and fill is not None and all(channel > 0.97 for channel in fill)


def _hide_backgrounds(doc: pymupdf.Document) -> None:
    """Take the slide master's background picture off every page in memory (the file on disk is not
    changed), so a crop shows the figure on white. The grey grid of CENG415 ch2 showed in the left part
    of the cut diagram of slide 56 (run 8bafe4764f57, row 195). A background is a picture covering
    most of the page on more than REPEAT_SHARE of the pages, so a scanned page is never one."""
    if doc.page_count < 3:
        return
    uses: Counter = Counter()
    first: dict[int, pymupdf.Page] = {}
    for page in doc:
        page_area = page.rect.width * page.rect.height
        for xref in {image[0] for image in page.get_images(full=True)}:
            if any(rect.width * rect.height >= 0.5 * page_area for rect in page.get_image_rects(xref)):
                uses[xref] += 1
                first.setdefault(xref, page)
    for xref, count in uses.items():
        if count > REPEAT_SHARE * doc.page_count:
            first[xref].delete_image(xref)


def unseen_labels(slide: SlideIR, page: pymupdf.Page, area: pymupdf.Rect) -> list[str]:
    """The text boxes of the slide that sit inside the drawn diagram `area` but are not text in the
    PDF: PowerPoint draws rotated text as shapes. They are in the crop, so they are its labels. The
    arrows "Seq=92, 8 bytes data" and "ACK=100" of CENG415 ch3 slide 60 stayed slide text, and the
    slide lost them when it showed the diagram (row 207)."""
    # Only the text inside the diagram: "FIN" and "ACK" beside the arrows of slide 50 are also words
    # of its bullets.
    shown = "".join(_words(page.get_text(clip=area)))
    found = []
    for element in slide.elements:
        if not element.place or not label_box(element):
            continue
        left, top, right, bottom = element.place
        middle = pymupdf.Point(page.rect.x0 + (left + right) / 2 * page.rect.width,
                               page.rect.y0 + (top + bottom) / 2 * page.rect.height)
        letters = "".join(_words(element.text))
        if letters and middle in area and letters not in shown:
            found += [paragraph.text for paragraph in element.paragraphs] or [element.text]
    return found


def extract(pdf_path: Path, slides: list[SlideIR], out_dir: Path) -> None:
    """Crop every figure of every page and record it on its slide, with the number of drawn
    shapes (pages and slides in the same order). Pictures and drawn diagrams are both figures.
    A picture inside or touching a drawn diagram (an icon, a photo in it) is part of that diagram."""
    with pymupdf.open(pdf_path) as doc:
        repeated = repeated_drawings(doc)
        running = running_texts(doc)
        found_areas = find_areas(doc, {index for index, slide in enumerate(slides) if not slide.elements})
        logos = repeated_pictures(doc)
        _hide_backgrounds(doc)
        for slide, page, areas in zip(slides, doc, found_areas):
            slide.shapes = count_shapes(page)
            drawn = drawn_areas(page, repeated, doc.page_count, slide.title, slide.elements, running)
            drawn += [found for found in bracket_equations(page)
                      if not any(found[0].intersects(rect) for rect, _, _ in drawn)]
            drawn = [(rect, labels + unseen_labels(slide, page, rect), strays) for rect, labels, strays in drawn]
            found: list[tuple[pymupdf.Rect, int, list[str] | None]] = []
            _clear_text(page, [stray for _, _, strays in drawn for stray in strays])
            for rect, labels, _ in drawn:
                for picture, _ in areas:
                    if picture.intersects(rect):
                        rect = rect | picture
                # Saved at a size that follows its size on the slide: a small legend saved as wide as
                # the main diagram was shown as big as it, and pushed it off the slide (row 170).
                found.append((rect, min(MAX_WIDTH_PX, round(rect.width * DRAWN_PX_PER_PT)), labels))
            found += [(picture, max(width, 600), None) for picture, width in areas
                      if not any(picture.intersects(rect) for rect, _, labels in found if labels is not None)]
            slide.loose_shapes = loose_shapes(page, [rect for rect, _, _ in found], repeated, doc.page_count)
            # A header or footer inside a cut diagram is cleared from it (row 293).
            _clear_text(page, [rect for rect, text, _ in _text_blocks(page)
                               if any(rect.intersects(area) for area, _, labels in found if labels is not None)
                               and _is_running_text(page, rect, text, running)])
            pictures = [rect for rect, _, labels in found if labels is None]
            if pictures:
                top, bottom = _bands(page, repeated, doc.page_count, slide.title)
                _clear_text(page, _text_over(page, pictures, slide.title))
                _clear_crossing(page, pictures, [rect for rect, _, labels in found if labels is not None])
                # On a slide that is one picture, the logo over it stays, as on the original: blanked, it
                # left a white box in the illustration of EECE 503P C0 slide 75 (row 337).
                if slide.elements:
                    _blank_pictures(page, logos)
                # A picture reaching into the header or footer band is cut at its edge, unless that
                # would leave little of it (a full page picture, a cover).
                found = [(_inside_bands(rect, top, bottom), width, labels) if labels is None else (rect, width, labels)
                         for rect, width, labels in found]
            slide.figures = []
            ordered = reading_order(found)
            taken = take_all_labels(slide, [labels for _, _, labels in ordered if labels is not None])
            saved: set[str] = set()
            for index, (rect, pixel_width, labels) in enumerate(ordered, start=1):
                # One pixel under the target, because the crop is rounded outwards to whole pixels.
                zoom = (min(MAX_WIDTH_PX, pixel_width) - 1) / rect.width
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=rect, alpha=False)
                figure_id = f"s{slide.number}f{len(slide.figures) + 1}"     # a dropped duplicate leaves no gap
                name = f"figure_{figure_id}.png"
                width, height = pixmap.width, pixmap.height
                if labels is None and slide.elements:
                    # A picture is saved without the empty border its cleared text left (row 283). A
                    # scanned page (no text) is kept whole: it is the slide itself.
                    # Only the saved image is trimmed: the box stays the picture's area, whose words
                    # check a rebuilt diagram's labels.
                    png, width, height, _ = _trimmed(pixmap)
                    (out_dir / name).write_bytes(png)
                    # The same picture placed twice (EECE 490 C3 slide 94) is one figure.
                    digest = hashlib.sha1(png).hexdigest()
                    if digest in saved:
                        (out_dir / name).unlink(missing_ok=True)
                        continue
                    saved.add(digest)
                else:
                    pixmap.save(out_dir / name)
                figure = Figure(id=figure_id, file=name, width=width, height=height,
                                box=[round(value, 2) for value in rect])
                if labels is not None:
                    figure.drawn = True
                    figure.labels = taken.pop(0)
                elif not slide.elements and rect.width * rect.height >= SCAN_AREA * page.rect.width * page.rect.height:
                    figure.scan = True
                if page.number == 0 and slide.number == 1 and is_cover(slide):
                    figure.cover = True
                slide.figures.append(figure)


# -------------------------------------------------------------- at a run
def sources(deck_dir: Path, slides: list[SlideIR]) -> dict[str, dict]:
    """Each figure of the slides as {"src": data URL, "alt", "width", "height"}, ready to embed."""
    found: dict[str, dict] = {}
    for slide in slides:
        for figure in slide.figures:
            path = deck_dir / figure.file
            if not path.exists():
                continue
            data = base64.b64encode(path.read_bytes()).decode("ascii")
            mime = "image/svg+xml" if path.suffix.lower() == ".svg" else "image/png"
            # The alt text is the slide title: the text checks read alt text, and anything
            # else would be text that is not on the slide.
            found[figure.id] = {"src": f"data:{mime};base64," + data, "alt": slide.title,
                                "width": figure.width, "height": figure.height}
            if figure.vision_place:
                found[figure.id]["vision_place"] = figure.vision_place
            if figure.vision_kind:
                found[figure.id]["vision_kind"] = figure.vision_kind
            if figure.drawn:                  # a drawn illustration is sized to be read (render.picture_place)
                found[figure.id]["drawn"] = True
            # A figure taken from a free source shows its credit; a generated one says it is AI made (visual_progress).
            if figure.vision_caption.startswith("Image: "):
                found[figure.id]["credit"] = figure.vision_caption
            elif figure.vision_caption == AI_IMAGE_LABEL:
                found[figure.id]["ai_image"] = True
            if figure.explain:
                found[figure.id]["explain"] = figure.explain
    return found


def prompt_line(slide: SlideIR) -> str:
    """The figure ids the model may place. The cover's pictures (its logo, its title drawn as a picture)
    are not offered: offered as optional, the model still put the cut title pieces in a figure layout
    (CENG415 ch1 slide 1, rows 182 and 184), so the cover gets the title layout."""
    offered = [figure for figure in slide.figures if not figure.cover and not figure.logo and not figure.slot]
    if not offered:
        return ""
    line = "[figures] " + ", ".join(
        f"{figure.id} ({figure.vision_kind}: {figure.vision_name})" if figure.vision_kind else figure.id
        for figure in offered)
    scans = [figure.id for figure in offered if figure.scan]
    if scans:
        line += (f" ({', '.join(scans)} {'is' if len(scans) == 1 else 'are'} the scanned slide itself: "
                 "leave it out when you write its text)")
    alone = only_content(slide)
    shown = [figure.id for figure in offered if figure.id in alone]
    if shown:
        line += (f" ({', '.join(shown)} {'is a picture' if len(shown) == 1 else 'are pictures'} of text and all the "
                 "slide has: show it, and do not write its text, which is below only to say what it shows)")
    written = [figure.id for figure in offered if not figure.scan and figure.id not in alone
               and any(element.figure == figure.id for element in slide.elements)]
    if written:
        line += (f" ({', '.join(written)} {'is a picture' if len(written) == 1 else 'are pictures'} of text, "
                 "written out below: show the picture or write its text, not both)")
    return line


def only_content(slide: SlideIR) -> set[str]:
    """The pictures of text that are all a slide has: every text of the slide was read from them, and
    none is the scanned page. They must show, their text is no stand-in for them: the tweet of EECE 503P
    C0 slide 21 became a callout of its two lines (run 9db95dd785f7, row 330)."""
    if not slide.elements or any(not element.from_picture or not element.figure for element in slide.elements):
        return set()
    return {element.figure for element in slide.elements}


def drop_unknown(ids: list[str], slides: list[SlideIR]) -> tuple[list[str], list[str]]:
    """(ids that are figures of `slides`, ids that are not). A model sometimes lists an id for a slide
    with no figure (s16f1 for a table slide). It can never be shown, so code leaves it out and the
    reply gets a warning (replies.FIGURE_DROPPED), not a failed figures check."""
    owned = {figure.id for slide in slides for figure in slide.figures}
    return [i for i in ids if i in owned], [i for i in ids if i not in owned]


def dropped_note(dropped: list[str]) -> list[str]:
    from .replies import FIGURE_DROPPED
    return [f"{FIGURE_DROPPED}: {', '.join(dict.fromkeys(dropped))}."] if dropped else []


def no_room(figures: dict[str, dict], figure_ids: list[str]) -> None:
    """Show these rebuilt figures as their pictures from now on, in the editor too, as a diagram too
    tall for a slide is (on_fixed_slides). Kept on the diagram's record (diagrams.restore)."""
    for figure_id in figure_ids:
        figures[figure_id] = {**figures[figure_id], "fits_slide": False}
        record = figures[figure_id].get("record")
        if record is not None:
            record["no_room"] = True


def on_fixed_slides(known: dict[str, dict] | None) -> dict[str, dict]:
    """The figures as a page that can not scroll shows them (template slides, lesson slides style):
    a diagram too tall for a slide ("fits_slide" False) shows its picture instead (row 96, row 97)."""
    return {figure_id: ({key: value for key, value in figure.items() if key != "diagram"}
                        if figure.get("fits_slide") is False else figure)
            for figure_id, figure in (known or {}).items()}


# A new picture from an image model says so on the page, as a small tag in its corner (render.py and
# lesson_render.py style it). Screen readers read it as the figure's caption.
AI_IMAGE_LABEL = "AI image"


def figure_html(ids: list[str], known: dict[str, dict]) -> str:
    """The <figure> elements for `ids`. An id with no picture is left out (the figures check reports it).
    A figure rebuilt as a diagram is shown as that diagram."""
    parts = []
    for figure_id in dict.fromkeys(ids):
        figure = known.get(figure_id)
        if figure and figure.get("hidden"):
            continue                       # the lecturer chose no picture (row 228)
        if figure and figure.get("diagram"):
            parts.append(figure["diagram"])
        elif figure:
            # A new picture from an image model (edits.py) says so on the page, since nothing checked it.
            label = (f'<figcaption class="ai-image" data-role="ui">{AI_IMAGE_LABEL}</figcaption>'
                     if figure.get("ai_image") else "")
            if figure.get("credit"):          # a free licence asks for its credit next to the picture
                label = f'<figcaption class="ai-image credit" data-role="ui">{escape(figure["credit"])}</figcaption>'

            # Small and medium are the lecturer's sizes (figure_size, row 248); large is the default.
            size = f' data-size="{figure["size"]}"' if figure.get("size") in ("small", "medium") else ""
            # The slide's own sentence the picture explains, under it (visual_progress.explain_pictures).
            if figure.get("explain"):
                label += f'<figcaption class="fig-explain">{escape(figure["explain"])}</figcaption>'
            parts.append(f'<figure class="fig" data-figure="{escape(figure_id)}"{size}>'
                         f'<img src="{escape(figure["src"])}" alt="{escape(figure["alt"])}" '
                         f'width="{int(figure["width"])}" height="{int(figure["height"])}">{label}</figure>')
    return "".join(parts)


def check_figures(placed: list[tuple[str, list[int]]], slides: list[SlideIR], keep: bool = False,
                  html: str | None = None, removed: set[str] | None = None) -> dict | None:
    """Every figure of the slides must be placed exactly once, and only figures of these slides.

    `placed` is (figure id, slide numbers of the section or slide it was put in), as the model
    wrote it. `html` is the built page: a figure counts as shown only when it is really on it,
    so a plan that lists a figure where it can not be shown still fails.
    With `keep`, a figure must stay with its own slide. None when there is nothing to check.
    """
    owner = {figure.id: slide.number for slide in slides for figure in slide.figures}
    uncut = not_cut_out(slides)
    if not owner and not placed and not uncut:
        return None
    findings: list[dict] = []
    used = Counter(figure_id for figure_id, _ in placed)
    on_page = set(_SHOWN.findall(html)) if html is not None else set(used)
    # Optional: the scanned page, the cover's pictures, copies of the course logo, the place for an AI
    # picture on a creative slide, and a picture of text whose text is written out (the text check
    # then asks for that text, ocr.py).
    written = {element.figure for slide in slides for element in slide.elements if element.figure}
    written -= {figure_id for slide in slides for figure_id in only_content(slide)}        # row 330
    scans = {figure.id for slide in slides for figure in slide.figures
             if figure.scan or figure.cover or figure.logo or figure.slot or figure.id in written}
    scans |= removed or set()      # the lecturer chose no picture for these (row 228)
    for figure_id, number in owner.items():
        if figure_id not in on_page and figure_id not in scans:
            listed = " It is listed, but where it was put a figure can not be shown." if used[figure_id] else ""
            findings.append({"kind": "missing_figure",
                             "detail": f"Figure {figure_id} from slide {number} is not on the page.{listed}"})
    for figure_id, count in used.items():
        if figure_id not in owner:
            findings.append({"kind": "unknown_figure", "detail": f"'{figure_id}' is not a figure of these slides."})
        elif count > 1:
            findings.append({"kind": "repeated_figure", "detail": f"Figure {figure_id} is shown {count} times."})
    if keep:
        for figure_id, numbers in placed:
            if figure_id in owner and numbers and owner[figure_id] not in numbers:
                findings.append({"kind": "moved_figure",
                                 "detail": f"Figure {figure_id} belongs to slide {owner[figure_id]} but was "
                                           f"placed with slide(s) {', '.join(map(str, numbers))}."})
    shown = sum(1 for figure_id in owner if figure_id in on_page)
    if findings:
        status, summary = "fail", f"{len(findings)} problem(s) with figures"
    elif uncut:
        status = "warn"
        summary = (f"All {shown} figure(s) from the slides are shown, but " if owner else "") + \
                  f"{len(uncut)} drawn diagram(s) could not be cut out of the slide, so they are not on the page"
    else:
        status, summary = "pass", f"All {shown} figure(s) from the slides are shown"
    return {"name": "figures", "label": "Figures from the slides", "status": status, "summary": summary,
            "findings": findings + uncut}


def not_cut_out(slides: list[SlideIR]) -> list[dict]:
    """A finding for each slide with many drawn shapes outside its figures: a diagram drawn with shapes
    that drawn_areas() could not cut out, because the slide's text is mixed into it. It is not on the
    new page, and the check passed anyway: 7 slides of CENG415 ch1 passed with no diagram (row 166).
    A table drawn with lines is read as a table, so a slide with a table is left out."""
    return [{"kind": "diagram_not_cut",
             "detail": f"Slide {slide.number} has a diagram drawn with shapes that could not be cut out, "
                       "so it is not on the new page. Compare with the original slide."}
            for slide in slides
            if (slide.loose_shapes or 0) >= LOOSE_SHAPES_WARN
            and not any(element.kind == "table" for element in slide.elements)]


def skipped(reason: str) -> dict:
    return {"name": "figures", "label": "Figures from the slides", "status": "skipped",
            "summary": reason, "findings": []}
