"""Failures found in Gemini 3.5 Flash Lite run dfe4ecfe81c0 (ch01 slides 10 to 24, 20 October 2026).

1. Table rows counted as lost although the model kept them: a cell holding only a number never
   counted as being on the page.
2. A rebuilt chart's own text was 15 px, so automatic fit could not shrink a screen 4% too tall.
3. A card title the model wrote ("Delayed Account Deactivation") failed the whole lesson as added text.
4. The old label of the free slide structure read as if the model may change the wording.
"""
import json

import pytest

from pipeline import diagram_render, diagrams, knobs as knob_defs, lesson
from pipeline.checks import LayoutChecker
from pipeline.checks.lesson_text import check_lesson_text
from pipeline.lesson_render import render_lesson
from pipeline.schemas import Theme

THEME = Theme()
ROWS = ["1 | Linux Kernel | Linux | OS | 1705", "2 | Windows Server 2022 | Microsoft | OS | 400"]
SLIDE_14 = ("An employee is fired and a message is sent to deactivate his account. He intercepts the message, "
            "delays it and performs a final access to sensitive information (man-in-the-middle)")


def table_html(rows: list[list[str]]) -> str:
    cells = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<html><body><table>{cells}</table></body></html>"


def checks(html: str, texts: list[str]) -> dict:
    return {check["name"]: check for check in check_lesson_text(html, texts, 0.8, [], 12)}


# ------------------------------------------------------------------ 1
def test_a_table_row_kept_by_the_model_is_not_lost():
    html = table_html([row.split(" | ") for row in ROWS])
    lost = checks(html, ROWS)["lost_text"]
    assert lost["status"] == "pass", lost["findings"]


def test_a_rank_cell_really_left_out_is_still_lost():
    html = table_html([row.split(" | ")[1:] for row in ROWS])        # no rank and no count column
    assert checks(html, ROWS)["lost_text"]["status"] == "fail"


# ------------------------------------------------------------------ 2
@pytest.fixture(scope="module")
def browser():
    with LayoutChecker() as checker:
        yield checker


def test_the_text_of_a_rebuilt_diagram_is_at_least_16_px(browser):
    """Automatic fit shrinks a screen up to 15% only while all text stays at 14 px or more. Picture
    screens have 16 px text, so a diagram's own text must not be smaller."""
    if not browser.available:
        pytest.skip(browser.reason)
    spec, _ = diagrams.parse_reply(json.dumps({
        "kind": "line_chart", "title": "Cost", "y_label": "Cost", "x_label": "Year", "categories": ["2019", "2020"],
        "series": [{"name": "A", "values": [1, 2]}, {"name": "B", "values": [2, 3]}]}), diagrams.KINDS)
    picture = {"src": "data:image/png;base64,iVBORw0KGgo=", "alt": "x", "width": 10, "height": 10}
    figure = diagram_render.render(spec, "s1f1", picture)
    page = f"<html><head><style>:root{{--primary:#123;--accent:#f90;--text:#111;--background:#fff}}{diagram_render.CSS}</style></head><body>{figure}</body></html>"
    data, _, _ = browser.measure(page, 14)
    smallest = browser._page.evaluate(
        "() => Math.min(...[...document.querySelectorAll('.diagram *')].filter(e => !e.closest('svg') && "
        "getComputedStyle(e).display !== 'none' && [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()))"
        ".map(e => parseFloat(getComputedStyle(e).fontSize)))")
    assert smallest >= 16


# ------------------------------------------------------------------ 3
def cards_page(*titles: str) -> str:
    plan = lesson.LessonPlan.model_validate({"title": "Security Violations", "sections": [{
        "component": "cards", "heading": "Security Violations", "source_slides": [14],
        "items": [{"title": title, "text": SLIDE_14} for title in titles]}]})
    return render_lesson(plan, THEME, lambda text: False, False)


def test_a_short_card_title_written_by_the_model_is_listed_not_failed():
    found = checks(cards_page("Delayed Account Deactivation"), [SLIDE_14])
    assert found["added_text"]["status"] == "pass", found["added_text"]["findings"]
    assert any(f["kind"] == "label" and "Delayed Account Deactivation" in f["detail"]
               for f in found["ai_text"]["findings"])


def test_a_long_card_title_written_by_the_model_fails():
    """A title is a label. Seven or more words of the model's own can not hide in one."""
    found = checks(cards_page("This topic will certainly be on the final exam"), [SLIDE_14])
    assert found["added_text"]["status"] == "fail"


def test_a_long_card_title_taken_from_the_slide_passes():
    found = checks(cards_page("An employee is fired and a message is sent to deactivate his account"), [SLIDE_14])
    assert found["added_text"]["status"] == "pass"
    assert not [f for f in found["ai_text"]["findings"] if f["kind"] == "label"]


def test_the_prompt_asks_for_card_titles_from_the_slide():
    system = knob_defs.defaults()["system_lesson"]
    assert "card" in system and "title" in system and "slide's own words" in system



def test_a_short_step_title_written_by_the_model_is_a_label_like_a_card_title():
    """Settings sweep: "Step 1" and "2. Key Generation" failed lessons as added text, because step
    titles were drawn with no label role while card titles had one."""
    plan = lesson.LessonPlan.model_validate({"title": "Design", "sections": [{
        "component": "steps", "heading": "Design", "source_slides": [14],
        "items": [{"title": "Step 1", "text": SLIDE_14}]}]})
    found = checks(render_lesson(plan, THEME, lambda text: False, False), [SLIDE_14])
    assert found["added_text"]["status"] == "pass", found["added_text"]["findings"]
    assert any(f["kind"] == "label" and "Step 1" in f["detail"] for f in found["ai_text"]["findings"])

# ------------------------------------------------------------------ 4
def test_the_structure_setting_says_the_wording_is_kept():
    knob = knob_defs.KNOB_INDEX["lesson_structure"]
    free = dict(knob["options"])["free"]
    assert "expand" not in free and "screens" in free
    assert "wording" in dict(knob["expect"])["free"]


def test_automatic_fit_never_shrinks_chart_numbers_under_the_smallest_size(browser):
    """Replaying the run with 16 px diagram text, automatic fit shrank the VulnDB screen and its chart
    numbers fell to 13.2 px: the fit measured SVG text at its CSS size, not its size on screen."""
    if not browser.available:
        pytest.skip(browser.reason)
    page = ('<html><body><div class="screen active"><div class="inner"><svg viewBox="0 0 1000 100" style="width:500px">'
            '<text x="0" y="50" style="font-size:30px">tiny</text></svg><p style="font-size:20px">big</p></div></div></body></html>')
    data, _, _ = browser.measure(page, 14, probe=lesson.SCREEN_PROBE)
    assert data["probe"][0][2] == pytest.approx(15, abs=0.5)          # 30 units at half scale, not 30


def test_chart_numbers_leave_room_for_automatic_fit():
    """Capped in slides style, a chart's numbers must stay above 14 px after the largest automatic fit."""
    capped_scale = diagram_render.SLIDES_MIN_HEIGHT_PX / diagram_render.WIDE["chart"][1]
    assert diagram_render.FONT * capped_scale * 0.93 >= 14          # the fit this run needed
