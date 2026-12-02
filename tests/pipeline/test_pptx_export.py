"""The editable PowerPoint download: each slide rebuilt from its page as PowerPoint objects."""
from __future__ import annotations

import io

import pytest
from pptx import Presentation
from pptx.oxml.ns import qn

from pipeline import pptx_export
from pipeline.checks import LayoutChecker
from pipeline.render import render_slide
from pipeline.schemas import SlideSpec, Theme

THEME = Theme(primary="#0B6E85", accent="#4F9EAF", text="#1A1A1A", background="#FFFFFF")


@pytest.fixture(scope="module")
def browser():
    with LayoutChecker() as checker:
        if not checker.available:
            pytest.skip(checker.reason)
        yield checker


def _deck(browser, pages: list[str]):
    return Presentation(io.BytesIO(pptx_export.build(pages, browser)))


def _page(spec: dict, number: int = 1, total: int = 1) -> str:
    return render_slide(SlideSpec.model_validate(spec), THEME, number, total, footer="CENG415 · Chapter 1")


def _texts(slide) -> list[str]:
    return [shape.text_frame.text for shape in slide.shapes if shape.has_text_frame and shape.text_frame.text]


def test_a_bullet_slide_is_text_with_powerpoints_own_bullets(browser):
    deck = _deck(browser, [_page({"layout": "bullets", "title": "What is a protocol?", "items": [
        "Format of messages", {"text": "Order of messages", "sub": ["request first", "then response"]}]}, 3, 17)])
    slide = deck.slides[0]
    assert deck.slide_width == 12192000 and deck.slide_height == 6858000      # 16:9, 1280 by 720
    assert slide.shapes.title.text_frame.text == "What is a protocol?"
    assert not [shape for shape in slide.shapes if shape.shape_type == 13]       # no pictures at all
    body = next(shape for shape in slide.shapes if shape.has_text_frame and "Format" in shape.text_frame.text)
    paragraphs = body.text_frame.paragraphs
    assert [p.text for p in paragraphs] == ["Format of messages", "Order of messages", "request first",
                                            "then response"]
    assert [p._p.pPr.get("lvl") for p in paragraphs] == ["0", "0", "1", "1"]
    chars = [p._p.pPr.find(qn("a:buChar")).get("char") for p in paragraphs]
    assert chars == ["■", "■", "□", "□"]                     # filled, then hollow
    color = paragraphs[0]._p.pPr.find(qn("a:buClr"))[0].get("val")
    assert color == "4F9EAF"                                                     # the accent, as on the page
    assert "CENG415 · Chapter 1" in _texts(slide) and "3 / 17" in _texts(slide)


def test_steps_are_numbered_by_powerpoint(browser):
    slide = _deck(browser, [_page({"layout": "steps", "title": "How a packet travels",
                                   "items": ["Split", "Forward", "Join"]})]).slides[0]
    body = next(shape for shape in slide.shapes if shape.has_text_frame and "Split" in shape.text_frame.text)
    numbers = [p._p.pPr.find(qn("a:buAutoNum")) for p in body.text_frame.paragraphs]
    assert all(n is not None and n.get("type") == "arabicPlain" for n in numbers)


def test_equation_in_a_numbered_step_does_not_cover_its_explanation(browser):
    from zipfile import ZipFile

    from lxml import etree

    html = _page({"layout": "steps", "title": "Attention scores", "items": [
        "Raw attention score: for tokens m, n, score(m, n) = (q_m · k_n)/(√d_k), "
        "where d_k is the dimension of the key vectors.",
        "Normalize the score with softmax.",
    ]})
    native = pptx_export.build([html], browser, profile="native_powerpoint")
    slide = Presentation(io.BytesIO(native)).slides[0]
    introduction = next(shape for shape in slide.shapes
                        if shape.has_text_frame and "Raw attention score:" in shape.text)
    explanation = next(shape for shape in slide.shapes
                       if shape.has_text_frame and "dimension of the key vectors" in shape.text)
    assert introduction != explanation
    assert introduction.top < explanation.top
    bullet = introduction.text_frame.paragraphs[0]._p.pPr.find(qn("a:buAutoNum"))
    assert bullet is not None and bullet.get("startAt", "1") == "1"
    with ZipFile(io.BytesIO(native)) as package:
        xml = etree.fromstring(package.read("ppt/slides/slide1.xml"))
    equations = xml.xpath("//*[local-name()='oMath']/ancestor::*[local-name()='sp'][1]")
    assert equations
    off = equations[0].find(f".//{qn('a:off')}")
    assert introduction.top < int(off.get("y")) < explanation.top


def test_a_quiz_numbers_its_options_with_letters(browser):
    slide = _deck(browser, [_page({"layout": "quiz", "title": "Check yourself", "question": "Which layer routes?",
                                   "options": ["Link", "Network"], "answer_index": 1,
                                   "explanation": "IP chooses the path."})]).slides[0]
    body = next(shape for shape in slide.shapes if shape.has_text_frame and "Link" in shape.text_frame.text)
    assert body.text_frame.paragraphs[0]._p.pPr.find(qn("a:buAutoNum")).get("type") == "alphaUcPeriod"
    assert any("IP chooses the path." in text for text in _texts(slide))


def test_a_table_is_a_powerpoint_table(browser):
    slide = _deck(browser, [_page({"layout": "table", "title": "Grades", "headers": ["Part", "Weight"],
                                   "rows": [["Midterm", "35%"], ["Final", "45%"]]})]).slides[0]
    table = next(shape for shape in slide.shapes if shape.has_table).table
    assert [[cell.text for cell in row.cells] for row in table.rows] == [
        ["Part", "Weight"], ["Midterm", "35%"], ["Final", "45%"]]
    header_fill = table.cell(0, 0)._tc.tcPr.find(qn("a:solidFill"))[0].get("val")
    assert header_fill == "0B6E85"                                               # the main colour
    assert table.cell(1, 0)._tc.tcPr.find(qn("a:lnB")) is not None              # the line under each row


def test_the_cover_keeps_its_colour_and_its_title_above_it(browser):
    slide = _deck(browser, [_page({"layout": "title", "title": "Communication Networks",
                                   "subtitle": "Chapter 1"})]).slides[0]
    tree = list(slide.shapes)
    title = slide.shapes.title
    boxes = [shape for shape in tree if shape.shape_type == 1 and shape.fill.type == 1
             and str(shape.fill.fore_color.rgb) == "0B6E85"]
    assert boxes and tree.index(title) > tree.index(boxes[0])                    # drawn over the cover
    assert title.text_frame.text == "Communication Networks"


def test_a_drawn_figure_is_kept_as_a_picture_as_big_as_what_it_draws(browser):
    html = ("<html><body style='margin:0;width:1280px;height:720px'><h1>Chart</h1>"
            "<div class='fig' style='position:absolute;left:100px;top:300px;width:400px;height:200px'>"
            "<svg width='400' height='200' style='overflow:visible'><rect width='400' height='200' fill='red'/>"
            "<text x='0' y='-20' class='dg-title'>Above the box</text></svg></div>"
            "<button>Show the numbers</button></body></html>")
    slide = _deck(browser, [html]).slides[0]
    pictures = [shape for shape in slide.shapes if shape.shape_type == 13]
    assert len(pictures) == 1
    assert pictures[0].top < 300 * pptx_export.EMU_PER_PX                       # the title above it is in
    assert not any("Show the numbers" in text for text in _texts(slide))         # buttons are left out


def test_a_slide_with_no_title_has_no_empty_title_box(browser):
    html = "<html><body style='margin:0;width:1280px;height:720px'><p>Only a line</p></body></html>"
    slide = _deck(browser, [html]).slides[0]
    assert not any(shape.is_placeholder for shape in slide.shapes)
    assert _texts(slide) == ["Only a line"]


def test_a_title_pill_is_drawn_under_its_title_not_over_it(browser):
    # Row 239 (CENG415 Chapter 2, ember template): an inline-block title with its own background
    # was read as words of the content area, so its pill was drawn over it and the title vanished.
    css = (".content > h1 { display: inline-block; background: var(--primary); color: var(--background);"
           " padding: 12px 28px; border-radius: 50px; }")
    page = render_slide(SlideSpec.model_validate({"layout": "bullets", "title": "Application layer",
                                                  "items": ["We will cover", "2.1 Principles"]}),
                        THEME, 2, 76, template_css=css)
    slide = _deck(browser, [page]).slides[0]
    shapes = list(slide.shapes)
    title = slide.shapes.title
    assert title is not None and title.text_frame.text == "Application layer"
    pill = next(i for i, shape in enumerate(shapes) if shape.name.startswith("Rounded Rectangle"))
    assert pill < shapes.index(title)


def test_cards_and_a_key_point_export_with_every_word_and_level(browser):
    # Row 251: the two new layouts. Each card's box is drawn under its words, and the levels stay.
    cards = _page({"layout": "cards", "title": "Classes of computers",
                   "items": ["Desktop", {"text": "Servers", "sub": ["Network based"]}, "Embedded", "Mobile"]})
    key = _page({"layout": "key_point", "title": "Binary", "text": "Hardware understands voltages",
                 "items": ["Ex. 0v or 5v", "We call a 0 or a 1 a bit"]})
    deck = _deck(browser, [cards, key])
    words = " ".join(_texts(deck.slides[0]))
    for text in ("Desktop", "Servers", "Network based", "Embedded", "Mobile"):
        assert text in words
    assert sum(shape.name.startswith(("Rectangle", "Rounded Rectangle")) for shape in deck.slides[0].shapes) >= 4
    words = " ".join(_texts(deck.slides[1]))
    assert "Hardware understands voltages" in words and "We call a 0 or a 1 a bit" in words


def test_a_number_drawn_in_a_circle_keeps_a_colour_that_shows(browser):
    # Row 365: a template draws each step number white in a filled circle. PowerPoint draws no circle,
    # so the numbers of EENG798S C2 slide 2 came out white on the white slide. They take the circle's colour.
    circles = ("ol>li::before{background:var(--primary);color:#FFFFFF;border-radius:50%;width:1.2em;"
               "height:1.2em;text-align:center}")      # as the admin template of that run draws them
    spec = SlideSpec.model_validate({"layout": "steps", "title": "Chapter Objectives",
                                     "items": ["Define LLMs", "Explain scale", "Explore behaviours"]})
    page = render_slide(spec, THEME, 2, 9, template_css=circles)
    slide = _deck(browser, [page]).slides[0]
    body = next(shape for shape in slide.shapes if shape.has_text_frame and "Define LLMs" in shape.text_frame.text)
    colours = {p._p.pPr.find(qn("a:buClr"))[0].get("val") for p in body.text_frame.paragraphs}
    assert colours == {"0B6E85"}                        # the circle's colour, the primary
    # Without a circle, as in the classic look, the number keeps its own colour.
    plain = _deck(browser, [_page({"layout": "steps", "title": "How a packet travels",
                                   "items": ["Split", "Forward", "Join"]})]).slides[0]
    body = next(shape for shape in plain.shapes if shape.has_text_frame and "Split" in shape.text_frame.text)
    assert body.text_frame.paragraphs[0]._p.pPr.find(qn("a:buClr"))[0].get("val") == "0B6E85"   # the primary
