"""Run 8bafe4764f57: CENG415 chapter 2 (76 slides, Gemini 3.5 Flash Lite), 13 slides failed.

Row 191: the automatic bullet fix matched a bullet to a one word heading that holds all of its own
words ("Bandwidth" in "... minimum amount of bandwidth ..."), took the bullet off and pulled it out
from under the heading (slides 17 and 23). The structure check also called a column heading inside
a longer bullet an extra bullet (slide 23), and two bullets that share words a merge (slide 35).
Row 192: drawn diagrams lost labels. A label with the title's word ("socket" on the slide "Socket")
was taken for the title, so the diagram was never cut out (slide 14). Two line labels used up the
words of the labels above them (slide 56), and a box the PDF cut in two was no label (slide 36).
The model was then asked to write those labels as slide text.
Row 193: a page that is one screenshot of a console had its misread text written out in place of
the picture, and the text ran off the slide (slide 71).
"""
import pymupdf

from pipeline import figures, ocr
from pipeline.checks.structure import check_structure, nest_items
from pipeline.schemas import Figure, Paragraph, SlideElement, SlideIR, Item


def _outline(*lines: tuple[str, bool]) -> list[dict]:
    return [{"text": text, "sub": False, "bullet": bullet} for text, bullet in lines]


# ---------------------------------------------------------------- row 191
def test_a_one_word_heading_does_not_take_the_bullets_under_it():
    """Slide 17: "Bandwidth" (plain) and its two bullets, which the model nested under it."""
    outline = _outline(("Data loss", False), ("some apps can tolerate some loss", True),
                       ("Bandwidth", False),
                       ("some apps (e.g., multimedia) require minimum amount of bandwidth", True),
                       ("other apps make use of whatever bandwidth they get", True))
    items = [Item(text="Data loss", sub=["some apps can tolerate some loss"]),
             Item(text="Bandwidth", sub=["some apps (e.g., multimedia) require minimum amount of bandwidth",
                                              "other apps make use of whatever bandwidth they get"])]
    nest_items(items, outline)
    assert [(item.text, item.bullet, len(item.sub)) for item in items] == [("Data loss", False, 1),
                                                                           ("Bandwidth", False, 2)]


def test_a_column_heading_inside_a_longer_bullet_is_not_an_extra_bullet():
    """Slide 23: "Nonpersistent HTTP" heads a column and is also inside "HTTP/1.0 uses nonpersistent HTTP"."""
    outline = _outline(("Nonpersistent HTTP", False), ("At most one object is sent over a TCP connection.", True),
                       ("HTTP/1.0 uses nonpersistent HTTP", True))
    html = ('<div class="col"><h2>Nonpersistent HTTP</h2><ul><li>At most one object is sent over a TCP '
            "connection.</li><li>HTTP/1.0 uses nonpersistent HTTP</li></ul></div>")
    assert check_structure(html, outline)["status"] == "pass"


def test_two_bullets_that_share_words_are_not_a_merge():
    """Slide 35: the second sub-bullet holds most words of the first only because they repeat."""
    outline = [{"text": "browser sends all HTTP requests to cache", "sub": False, "bullet": True},
               {"text": "object in cache: cache returns object", "sub": True, "bullet": True},
               {"text": "else cache requests object", "sub": True, "bullet": True}]
    html = ("<ul><li>browser sends all HTTP requests to cache<ul><li>object in cache: cache returns object</li>"
            "<li>else cache requests object from origin server, then returns object to client</li></ul></li></ul>")
    assert check_structure(html, outline)["status"] == "pass"
    merged = "<ul><li>object in cache: cache returns object else cache requests object</li></ul>"
    assert "merged" in {f["kind"] for f in check_structure(merged, outline)["findings"]}


# ---------------------------------------------------------------- row 192
def _element(index: int, *texts: str, bullet: bool = False, kind: str = "text") -> SlideElement:
    return SlideElement(id=f"s1e{index}", kind=kind, text="\n".join(texts),
                        paragraphs=[Paragraph(text=text, bullet=bullet) for text in texts])


def test_a_label_with_the_title_word_is_part_of_the_diagram(tmp_path):
    """Slide 14: the slide "Socket" has a diagram with a "socket" box in it."""
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=540)
    page.insert_text((140, 60), "Socket", fontsize=32)
    page.insert_text((30, 440), "• a process sends messages to its socket", fontsize=16)
    for y in (150, 230, 310):
        page.draw_rect(pymupdf.Rect(420, y, 560, y + 50), color=(0, 0, 0), fill=(0.2, 0.8, 0.7))
    page.draw_line(pymupdf.Point(490, 200), pymupdf.Point(490, 230))
    page.draw_line(pymupdf.Point(490, 280), pymupdf.Point(490, 310))
    page.insert_text((450, 180), "process", fontsize=14)
    page.insert_text((455, 260), "socket", fontsize=14)
    page.insert_text((440, 340), "TCP buffers", fontsize=14)
    doc.save(tmp_path / "deck.pdf")
    slide = SlideIR(number=1, title="Socket", elements=[
        _element(1, "Socket", kind="title"), _element(2, "a process sends messages to its socket", bullet=True),
        _element(3, "process"), _element(4, "socket"), _element(5, "TCP buffers")])
    figures.extract(tmp_path / "deck.pdf", [slide], tmp_path)
    assert len(slide.figures) == 1 and slide.figures[0].drawn
    assert sorted(slide.figures[0].labels) == ["TCP buffers", "process", "socket"]
    assert slide.source_texts(False) == ["Socket", "a process sends messages to its socket"]


def test_two_line_labels_leave_the_labels_above_them():
    """Slide 56: "Root DNS Servers" above "poly.edu / DNS servers"."""
    slide = SlideIR(number=1, title="DNS", elements=[
        _element(1, "Root DNS Servers"), _element(2, "com DNS servers"),
        _element(3, "poly.edu", "DNS servers"), _element(4, "yahoo.com", "DNS servers")])
    taken = figures.take_labels(slide, ["Root DNS Servers", "com DNS servers", "poly.edu DNS servers",
                                        "yahoo.com DNS servers"])
    assert sorted(taken) == sorted(["Root DNS Servers", "com DNS servers", "poly.edu", "DNS servers",
                                    "yahoo.com", "DNS servers"])
    assert slide.elements == []


def test_a_box_the_pdf_cut_in_two_is_still_a_label():
    """Slide 36: the PDF has "HTTP request msg If-modified-since:" and "<date>" as two pieces."""
    slide = SlideIR(number=1, title="Conditional get", elements=[
        _element(1, "HTTP request msg", "If-modified-since: <date>")])
    taken = figures.take_labels(slide, ["HTTP request msg If-modified-since:", "<date>", "HTTP response"])
    assert taken == ["HTTP request msg", "If-modified-since: <date>"] and slide.elements == []


# ---------------------------------------------------------------- row 193
def test_a_page_that_is_a_console_screenshot_keeps_its_picture(monkeypatch):
    lines = [ocr.Line(text=text, box=pymupdf.Rect(0, 20 * row, 300, 20 * row + 12), confidence=0.98)
             for row, text in enumerate(["TCP 127.0.0.1:895 activate:49251 ESTABLISHED",
                                         "TCP 192.168.1.6:49228 a96-6-40-13:https ESTABLISHED",
                                         "Reponse de 173.194.78.99 : octets=32 temps=59 ms TTL=43"])]
    monkeypatch.setattr(ocr, "text_share", lambda page, rect: 1.0)
    monkeypatch.setattr(ocr, "read", lambda page, rect: lines)
    figure = Figure(id="s71f1", file="f.png", width=672, height=475, box=[48, 78, 675, 521], scan=True)
    slide = SlideIR(number=71, figures=[figure])
    page = pymupdf.open().new_page(width=720, height=540)
    assert ocr._read_slide(slide, page, [figure])
    assert not figure.scan                                           # the picture must be shown
    assert all(element.figure == "s71f1" for element in slide.elements)
    assert slide.source_texts(False, {"s71f1"}) == []                # shown, its text is not asked for
    assert "ESTABLISHED" in " ".join(slide.source_texts(False))      # left out, its text is


# ---------------------------------------------------------------- row 195
def test_the_slide_background_is_not_in_a_cut_diagram(tmp_path):
    """Slide 56: the master's grey grid, a picture on every page, showed beside the cut tree."""
    grid = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 80, 60), False)
    grid.set_rect(grid.irect, (150, 150, 150))
    doc = pymupdf.open()
    xref = 0
    for number in range(4):
        page = doc.new_page(width=720, height=540)
        xref = page.insert_image(page.rect, pixmap=grid) if number == 0 else page.insert_image(page.rect, xref=xref)
    page = doc[0]
    page.insert_text((60, 60), "Hierarchy", fontsize=32)
    for x in (100, 300, 500):
        page.draw_rect(pymupdf.Rect(x, 200, x + 120, 260), color=(0, 0, 0), fill=(0.2, 0.6, 0.9))
    page.draw_line(pymupdf.Point(220, 230), pymupdf.Point(300, 230))
    page.draw_line(pymupdf.Point(420, 230), pymupdf.Point(500, 230))
    page.draw_line(pymupdf.Point(160, 260), pymupdf.Point(560, 300))
    doc.save(tmp_path / "deck.pdf")
    slides = [SlideIR(number=n, title="Hierarchy" if n == 1 else "") for n in range(1, 5)]
    figures.extract(tmp_path / "deck.pdf", slides, tmp_path)
    assert len(slides[0].figures) == 1 and slides[0].figures[0].drawn
    crop = pymupdf.Pixmap(str(tmp_path / slides[0].figures[0].file))
    assert crop.pixel(crop.width - 3, crop.height - 3) == (255, 255, 255)     # white, not the grey grid
    assert all(not slide.figures for slide in slides[1:])                     # the background is no figure
