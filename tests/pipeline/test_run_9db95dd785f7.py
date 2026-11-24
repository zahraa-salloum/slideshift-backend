"""Run 9db95dd785f7 (EECE 503P C0, slides mode, 83 slides, course logo in the footer).

Row 328: the footer logo reached 8 px above the footer band, so 40 slides whose figure filled the
slide failed "figure.fig overlaps img.foot-logo".
Row 329: slide 66's only picture covers 91% of the page and was left out as a background.
Row 330: slide 21 is one small picture of a tweet and no text; it was taken for a scanned page, so
the model was told to leave the picture out and wrote its two lines as a callout.
"""
import base64

import cv2
import numpy as np
import pymupdf
import pytest

from pipeline import figures, ocr
from pipeline.render import render_slide
from pipeline.schemas import Figure, SlideIR, SlideSpec, Theme


def _png(width: int, height: int) -> bytes:
    image = np.full((height, width, 3), 255, dtype=np.uint8)
    cv2.rectangle(image, (4, 4), (width - 5, height - 5), (90, 40, 30), -1)
    return bytes(cv2.imencode(".png", image)[1].tobytes())


def _uri(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode()


def test_the_footer_logo_stays_under_a_figure_that_fills_the_slide():
    from pipeline.checks import LayoutChecker
    from pipeline.checks.layout import check_layout

    figure = {"src": _uri(_png(1600, 900)), "alt": "", "width": 1600, "height": 900}
    html = render_slide(SlideSpec(layout="figure", title="Map of GitHub", figures=["s11f1"]), Theme(), 11, 83,
                        figures={"s11f1": figure}, footer="EENG798S · Chapter 0",
                        logo=_uri(_png(200, 200)), logo_place="footer")
    with LayoutChecker() as browser:
        if not browser.available:
            pytest.skip(browser.reason)
        data, _, _ = browser.measure(html, 14)
        assert not [item for item in data["overlaps"] if "foot-logo" in item], data["overlaps"]
        # A figure that really runs onto the footer is still caught.
        data, _, _ = browser.measure(html.replace("</style>", ".fig{position:relative;top:40px;left:-40px}</style>", 1), 14)
        assert [item for item in data["overlaps"] if "foot-logo" in item]
        assert check_layout(data, [])["status"] == "fail"


def _page_with(rect: pymupdf.Rect, title: str = "AI Agent as a Personal Study Assistant") -> pymupdf.Document:
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=405)
    page.insert_text((30, 30), title, fontsize=20)
    page.insert_image(rect, stream=_png(1693, 929))
    return doc


def test_a_big_picture_under_the_title_is_a_figure_but_a_full_page_one_is_not():
    with _page_with(pymupdf.Rect(2, 37, 723, 432)) as doc:          # slide 66: 91% of the page
        assert len(figures.find_areas(doc)[0]) == 1
    with _page_with(pymupdf.Rect(0, 0, 720, 405)) as doc:           # a background
        assert figures.find_areas(doc)[0] == []


TWEET = ["Andrej Karpathy @karpathy Jan 24, 2023", "The hottest new programming language is English"]


def _tweet_deck(path, rect: pymupdf.Rect) -> None:
    picture = pymupdf.open()
    page = picture.new_page(width=420, height=70)
    for row, line in enumerate(TWEET):
        page.insert_text((10, 26 + 30 * row), line, fontsize=15)
    png = page.get_pixmap(matrix=pymupdf.Matrix(3, 3)).tobytes("png")
    deck = pymupdf.open()
    deck.new_page(width=720, height=405).insert_image(rect, stream=png)
    deck.save(path)


def _read(path, rect: pymupdf.Rect) -> SlideIR:
    slide = SlideIR(number=21, figures=[Figure(id="s21f1", file="figure_s21f1.png", width=1260, height=210,
                                               box=list(rect))])
    ocr._start_worker()
    with pymupdf.open(path) as doc:
        assert ocr._read_slide(slide, doc[0], ocr.candidates(slide))
    return slide


def test_a_small_picture_alone_on_a_slide_shows_with_its_text_attached(tmp_path):
    rect = pymupdf.Rect(130, 140, 550, 210)                          # 10% of the slide
    _tweet_deck(tmp_path / "deck.pdf", rect)
    slide = _read(tmp_path / "deck.pdf", rect)
    text = slide.elements[0]
    assert text.from_picture and text.figure == "s21f1" and "programming language" in text.text
    assert not slide.figures[0].scan
    line = figures.prompt_line(slide)
    assert "all the slide has: show it, and do not write its text" in line
    assert "scanned" not in line and "not both" not in line
    # Left out, it fails the figures check; its text written out is no stand-in for it.
    check = figures.check_figures([], [slide], html="<html><body><p>x</p></body></html>")
    assert check["status"] == "fail"


def test_decks_read_before_are_read_again():
    # A picture page sized stays the scanned page: test_ocr.test_a_scanned_slide_gets_its_text_from_the_picture.
    assert ocr.VERSION == 2


# Row 335: slide 25's table has drawn cell lines and short cells ("Cry", "Paris", "n!"). The cells were
# taken for labels, so the lines became a drawn diagram and the table showed twice.
def _drawn_table() -> pymupdf.Document:
    doc = pymupdf.open()
    page = doc.new_page(width=720, height=405)
    page.insert_text((40, 40), "Why Is Predicting the Next Token Surprisingly Powerful?", fontsize=18)
    cells = [["Cry", "Play", "Paris", "London"], ["Read", "Write", "Beirut", "Moscow"]]
    for row, words in enumerate(cells):
        for column, word in enumerate(words):
            rect = pymupdf.Rect(60 + 150 * column, 180 + 40 * row, 210 + 150 * column, 220 + 40 * row)
            page.draw_rect(rect, color=(0.6, 0.6, 0.6), fill=(1, 0.9, 0.9), width=1)
            page.insert_text((rect.x0 + 10, rect.y0 + 25), word, fontsize=14)
    return doc


def test_a_table_drawn_with_lines_is_no_diagram():
    from collections import Counter

    from pipeline.schemas import SlideElement
    table = SlideElement(id="s25e2", kind="table", text="Cry | Play | Paris | London\nRead | Write | Beirut | Moscow")
    with _drawn_table() as doc:
        page = doc[0]
        assert figures.drawn_areas(page, Counter(), 1, "Why Is Predicting", [table]) == []
        # With no table read, its cells are boxes around text, which are no diagram either (row 341).
        assert figures.drawn_areas(page, Counter(), 1, "Why Is Predicting", []) == []
