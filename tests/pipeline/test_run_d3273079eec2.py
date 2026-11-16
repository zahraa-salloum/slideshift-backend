"""Run d3273079eec2: the first deck from another subject (digital logic, 25 slides, Gemini 3.5 Flash Lite).

1. The header and footer on every slide ("Advanced Digital Logic Design", "Dr. H. Hijazi", the page
   number) were read as slide content. "Dr. H. Hijazi" became the title of nine slides.
2. Sixteen page numbers were counted as lost text.
3. A section with no heading joined the screen above and made it 800 px tall on a 720 px screen.
4. The quiz had no source slides and no reason, and no check said so.
"""
import json

import pymupdf
import pytest

from pipeline import errors, ingest, lesson
from pipeline import knobs as knob_defs
from pipeline.checks.lesson_text import check_lesson_text
from tests.pipeline.test_lesson_layout import LONG_POINT, SLIDES, THEME, browser, plan, render, screens_of, section, slide  # noqa: F401

HEADER, LECTURER = "Advanced Digital Logic Design", "Dr. H. Hijazi"


def deck_pdf(path, pages: int, titles: dict[int, str], middle: str = "") -> None:
    """A 16:9 deck with a header, the lecturer in big letters and a page number on every page."""
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        page = doc.new_page(width=960, height=540)
        page.insert_text((20, 30), HEADER, fontsize=14)
        page.insert_text((700, 34), LECTURER, fontsize=30)
        if number in titles:
            page.insert_text((60, 150), titles[number], fontsize=26)
        page.insert_text((60, 250), f"Body text of slide {number}", fontsize=16)
        if middle:
            page.insert_text((60, 320), middle, fontsize=16)
        page.insert_text((20, 525), str(number), fontsize=12)
    doc.save(path)


def read(path) -> tuple[list, list[str]]:
    with pymupdf.open(path) as doc:
        return ingest._pdf_slides(doc)


# ------------------------------------------------------------------ 1
def test_the_header_and_footer_on_every_slide_are_left_out(tmp_path):
    deck_pdf(tmp_path / "d.pdf", 4, {1: "Design entry", 2: "Synthesis", 3: "Simulation"})
    slides, left_out = read(tmp_path / "d.pdf")
    texts = [element.text for s in slides for element in s.elements]
    assert not any(HEADER in text or LECTURER in text for text in texts)
    assert not any(text.strip().isdigit() for text in texts)
    assert HEADER in left_out and LECTURER in left_out
    assert [s.title for s in slides[:3]] == ["Design entry", "Synthesis", "Simulation"]
    assert slides[3].title != LECTURER


def test_a_slide_with_no_title_does_not_get_the_lecturer_as_title(tmp_path):
    deck_pdf(tmp_path / "d.pdf", 4, {})
    slides, _ = read(tmp_path / "d.pdf")
    assert all(s.title.startswith("Body text") for s in slides)       # the only text left is the biggest


def test_a_short_deck_keeps_everything(tmp_path):
    # Two slides are too few to tell a header from content. Only a page number alone at the bottom
    # edge is left out, on any number of slides (row 173).
    deck_pdf(tmp_path / "d.pdf", 2, {1: "Design entry"})
    slides, left_out = read(tmp_path / "d.pdf")
    assert all(text.isdigit() for text in left_out)
    assert any(LECTURER in e.text for e in slides[1].elements)


def test_text_repeated_in_the_middle_of_the_slides_is_content(tmp_path):
    deck_pdf(tmp_path / "d.pdf", 4, {1: "Design entry"}, middle="Remember the truth table")
    slides, _ = read(tmp_path / "d.pdf")
    assert all(any("Remember the truth table" in e.text for e in s.elements) for s in slides)


def test_a_repeated_pptx_text_box_at_the_bottom_is_left_out(tmp_path):
    from pptx import Presentation
    from pptx.util import Pt

    deck = Presentation()
    for number in range(1, 5):
        page = deck.slides.add_slide(deck.slide_layouts[5])          # title only
        page.shapes.title.text = f"Topic {number}"
        body = page.shapes.add_textbox(Pt(40), Pt(200), Pt(400), Pt(40))
        body.text_frame.text = f"Body text of slide {number}"
        footer = page.shapes.add_textbox(Pt(40), deck.slide_height - Pt(40), Pt(400), Pt(30))
        footer.text_frame.text = f"{LECTURER}, page {number}"
    deck.save(tmp_path / "d.pptx")
    slides, left_out = ingest._pptx_slides(tmp_path / "d.pptx")
    assert all(LECTURER not in e.text for s in slides for e in s.elements)
    assert all(any("Body text" in e.text for e in s.elements) for s in slides)
    assert [e.id for e in slides[0].elements] == ["s1e1", "s1e2"]     # numbered again, no gap
    assert len(left_out) == 1


# ------------------------------------------------------------------ 2
def test_a_page_number_alone_is_not_lost_text():
    html = "<html><body><p>Synthesis is the process of generating a logic circuit</p></body></html>"
    texts = ["Synthesis is the process of generating a logic circuit", "7", "13 / 25"]
    lost = {c["name"]: c for c in check_lesson_text(html, texts, 0.8, [], 12)}["lost_text"]
    assert lost["status"] == "pass", lost["findings"]


# ------------------------------------------------------------------ 3
TEXT_THEN_MORE = [section(1, "Stacks", "A stack is last in first out"),
                  {"component": "key_points", "heading": "", "items": ["Push adds an element on top"],
                   "source_slides": [1], "reason": "test"}]


def test_a_section_with_no_heading_is_marked_when_it_joins_the_screen_above():
    screens = screens_of(render(TEXT_THEN_MORE, layout="slides", alone=set()))
    assert len(screens) == 2 and 'data-joined="1"' in screens[1]


def test_a_section_with_no_heading_on_its_own_screen_keeps_the_heading_above():
    screens = screens_of(render(TEXT_THEN_MORE, layout="slides", alone={1}))
    assert len(screens) == 3
    assert "Push adds an element on top" in screens[2] and ">Stacks<" in screens[2]
    assert '<span class="n" data-role="ui">1</span>' in screens[2]   # same number as the section it continues


def test_a_screen_made_too_tall_by_a_section_with_no_heading_is_split(browser):
    lines = [f"{LONG_POINT} number {n}" for n in range(1, 17)]
    slides = [slide(1, "Trends", *lines)]
    reply = plan(section(1, "Trends", *lines[:8]),
                 {"component": "key_points", "heading": "", "items": lines[8:], "source_slides": [1], "reason": "test"})
    knobs = knob_defs.validate({"lesson_layout": "slides", "auto_fit": False})
    outcome = lesson.evaluate(reply, slides, THEME, knobs, browser, False)
    layout = next(c for c in outcome["checks"] if c["name"] == "layout")
    if not browser.available:
        pytest.skip(browser.reason)
    assert layout["status"] == "pass", layout["findings"]
    assert len(screens_of(outcome["html"])) == 3


# ------------------------------------------------------------------ 4
def test_a_section_with_no_source_slides_or_reason_is_a_format_warning():
    reply = json.dumps({"title": "Stacks", "subtitle": "", "sections": [
        section(1, "Stacks", "A stack is last in first out", "Push adds an element on top"),
        {"component": "quiz", "heading": "Review Quiz", "questions": [
            {"question": "Which is last in first out?", "options": ["A stack", "A queue"], "answer_index": 0}]}]})
    outcome = lesson.evaluate(reply, SLIDES, THEME, knob_defs.validate({"lesson_components": ["key_points", "quiz"]}), None, False)
    found = next(c for c in outcome["checks"] if c["name"] == "format")
    assert found["status"] == "warn"
    kinds = {f["error_type"] for f in found["findings"]}
    assert kinds == {"missing_fields"} and "missing_fields" in errors.LABELS
    assert len(found["findings"]) == 2 and all("Review Quiz" in f["detail"] for f in found["findings"])
