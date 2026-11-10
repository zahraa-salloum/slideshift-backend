"""Failures found in Gemini 3.5 Flash Lite run 5b131f7b42c7 (all 70 slides of ch01, slides style,
29 October 2026).

1. The lead line of a key points or steps section ("Have considered:", "Using this model requires
   us to:") was in the plan but never drawn, so it counted as lost text the model was blamed for.
2. In a stacked bar chart, hiding a series left the segments above it floating where they were.
3. "Which of the following is NOT one of the 4 basic tasks" has an answer that is on purpose not in
   the slides, and was flagged as a quiz answer not found in the slides.
4. The rank column of the tables on slides 16 and 17 (its header is empty) was left out again.
"""
import json

import pytest

from pipeline import diagram_render, diagrams, lesson
from pipeline.checks import LayoutChecker
from pipeline.lesson_render import render_lesson
from pipeline.schemas import Theme

THEME = Theme()


# ------------------------------------------------------------------ 1
@pytest.mark.parametrize("component, items", [
    ("key_points", [{"text": "X.800 standard."}]),
    ("steps", [{"title": "Step 1", "text": "Select appropriate gatekeeper functions"}]),
    ("flip_cards", [{"title": "Firewall", "text": "Limits access between a network and devices"}]),
])
def test_the_lead_line_of_every_list_component_is_drawn(component, items):
    plan = lesson.LessonPlan.model_validate({"title": "Summary", "sections": [{
        "component": component, "heading": "Summary", "source_slides": [70], "text": "Have considered:",
        "items": items}]})
    assert "Have considered:" in render_lesson(plan, THEME, lambda text: True, False)


def test_the_lead_line_of_a_table_is_drawn():
    plan = lesson.LessonPlan.model_validate({"title": "Trends", "sections": [{
        "component": "table", "heading": "Security Trends", "source_slides": [16],
        "text": "Vulnerabilities Reported in 2024 per Operating System",
        "headers": ["Product", "Count"], "rows": [["Linux Kernel", "1705"]]}]})
    assert "Vulnerabilities Reported in 2024" in render_lesson(plan, THEME, lambda text: True, False)


# ------------------------------------------------------------------ 2
@pytest.fixture(scope="module")
def browser():
    with LayoutChecker() as checker:
        yield checker


def test_hiding_a_series_of_a_stacked_chart_closes_the_gap(browser):
    """With MEDIUM hidden, each HIGH segment must start where LOW ends, not where MEDIUM ended."""
    if not browser.available:
        pytest.skip(browser.reason)
    spec, _ = diagrams.parse_reply(json.dumps({
        "kind": "bar_chart", "stacked": True, "categories": ["2001", "2002"],
        "series": [{"name": "LOW", "values": [100, 200]}, {"name": "MEDIUM", "values": [300, 300]},
                   {"name": "HIGH", "values": [50, 80]}]}), diagrams.KINDS)
    picture = {"src": "data:image/png;base64,iVBORw0KGgo=", "alt": "x", "width": 10, "height": 10}
    page = (f"<html><head><style>:root{{--primary:#123;--accent:#f90;--text:#111;--background:#fff}}"
            f"{diagram_render.CSS}</style></head><body>{diagram_render.render(spec, 's1f1', picture)}"
            f"<script>{diagram_render.SCRIPT}</script></body></html>")
    browser.measure(page, 14)
    tops = browser._page.evaluate("""() => {
        const svg = document.querySelector('svg.dg-wide');
        document.querySelector('.dg-key[data-series="1"]').click();
        const bar = (s, i) => svg.querySelectorAll(`g[data-series="${s}"] rect`)[i];
        return [0, 1].map(i => [+bar(0, i).getAttribute('y'), +bar(2, i).getAttribute('y') + +bar(2, i).getAttribute('height')]);
    }""")
    for low_top, high_bottom in tops:
        assert abs(low_top - high_bottom) < 0.5, tops



# ------------------------------------------------------------------ 3
TASKS = ["Design a suitable algorithm for the security transformation",
         "Generate the secret information (keys) used by the algorithm",
         "Develop methods to distribute and share the secret information"]


def quiz_warnings(options: list[str], answer: int, question: str) -> list[str]:
    plan = lesson.LessonPlan.model_validate({"title": "Q", "sections": [{
        "component": "quiz", "heading": "Quiz", "source_slides": [67],
        "questions": [{"question": question, "options": options, "answer_index": answer}]}]})
    source = lesson.Source(TASKS, 0.8)
    checked = lesson._quiz_answers(plan, source, {"status": "pass", "summary": "", "findings": []})
    return [f["detail"] for f in checked["findings"] if f["kind"] == "quiz_answer"]


def test_the_answer_to_a_not_question_is_not_expected_on_the_slides():
    options = TASKS[:2] + ["Physically manufacture secure hardware tokens"]
    assert quiz_warnings(options, 2, "Which of the following is NOT one of the 4 basic tasks?") == []


def test_a_not_question_still_needs_its_other_options_from_the_slides():
    options = [TASKS[0], "Buy a firewall from a trusted vendor", "Physically manufacture secure hardware tokens"]
    found = quiz_warnings(options, 2, "Which of the following is NOT one of the 4 basic tasks?")
    assert len(found) == 1 and "Buy a firewall" in found[0]


def test_a_plain_question_still_needs_its_answer_from_the_slides():
    assert quiz_warnings(["Physically manufacture secure hardware tokens", TASKS[0]], 0, "Which is a basic task?")


# ------------------------------------------------------------------ 4
def test_the_table_component_asks_to_keep_a_column_with_an_empty_header():
    assert "empty header" in lesson.COMPONENTS["table"][1]


def test_a_stacked_chart_in_billions_comes_back_whole_after_hiding_and_showing(browser):
    """Slide 33 (malware in billions): one click on a series key made every bar vanish for good,
    because the units per value were written with six decimals and became 0."""
    if not browser.available:
        pytest.skip(browser.reason)
    spec, _ = diagrams.parse_reply(json.dumps({
        "kind": "bar_chart", "stacked": True, "categories": ["2008", "2024"],
        "series": [{"name": "Malware", "values": [20_000_000, 1_090_000_000]},
                   {"name": "PUA", "values": [10_000_000, 280_000_000]}]}), diagrams.KINDS)
    picture = {"src": "data:image/png;base64,iVBORw0KGgo=", "alt": "x", "width": 10, "height": 10}
    page = (f"<html><head><style>:root{{--primary:#123;--accent:#f90;--text:#111;--background:#fff}}"
            f"{diagram_render.CSS}</style></head><body>{diagram_render.render(spec, 's1f1', picture)}"
            f"<script>{diagram_render.SCRIPT}</script></body></html>")
    browser.measure(page, 14)
    before, after = browser._page.evaluate("""() => {
        const boxes = () => [...document.querySelectorAll('svg.dg-wide rect.dg-bar')]
            .map(r => [+r.getAttribute('y'), +r.getAttribute('height')]);
        const first = boxes();
        const key = document.querySelector('.dg-key[data-series="1"]');
        key.click(); key.click();
        return [first, boxes()];
    }""")
    assert max(height for _, height in before) > 100
    for (y0, h0), (y1, h1) in zip(before, after):
        assert abs(y0 - y1) < 0.5 and abs(h0 - h1) < 0.5, (before, after)


# ------------------------------------------------------------------ 4, run a5f536acdb43
def table_lesson(headers: list[str], rows: list[list[str]]) -> dict:
    from pipeline import knobs as knob_defs
    from pipeline.schemas import SlideElement, SlideIR
    slide = SlideIR(number=16, title="Security Trends", elements=[
        SlideElement(id="t", kind="title", text="Security Trends"),
        SlideElement(id="e", kind="table", text=" | Product Name | Count\n1 | Linux Kernel | 1705\n2 | Windows Server | 400")])
    plan = {"title": "Trends", "sections": [{"component": "table", "heading": "Security Trends", "source_slides": [16],
                                            "headers": headers, "rows": rows}]}
    knobs = knob_defs.validate({"output_mode": "lesson", "lesson_components": list(lesson.COMPONENTS)})
    result = lesson.evaluate(json.dumps(plan), [slide], THEME, knobs, None, False, {})
    return next(check for check in result["checks"] if check["name"] == "lost_text")


def test_a_table_that_lost_a_column_says_so():
    """Run a5f536acdb43: the rank column of slide 16 was dropped, and the repair only heard that
    the numbers 6, 7, 8, 9 and 12 were missing, which it did not fix."""
    # A changed cell ("Windows Server 2022"), so code can not be sure which slide row it is and the
    # column is not put back. The finding then tells the repair.
    lost = table_lesson(["Product Name", "Count"], [["Linux Kernel", "1705"], ["Windows Server 2022", "400"]])
    assert lost["status"] == "fail"
    assert any("3 columns" in f["detail"] and "shows 2" in f["detail"] for f in lost["findings"])


def test_a_table_with_every_column_passes():
    lost = table_lesson(["", "Product Name", "Count"], [["1", "Linux Kernel", "1705"], ["2", "Windows Server", "400"]])
    assert not any("columns" in f["detail"] for f in lost["findings"])


# ------------------------------------------------------------------ run 5db815cef571
def test_hints_and_tags_are_big_enough_for_automatic_fit():
    """Screen 21 (flip cards and a chart) was 725 px on a 720 px screen and was not fitted: the
    "select to flip" hint was 14 px, the smallest text allowed, so no shrink at all was possible."""
    import re
    from pipeline import lesson_render
    for rule in (".hint{", ".tag{"):
        css = lesson_render.CSS[lesson_render.CSS.index(rule):]
        size = int(re.search(r"font-size:(\d+)px", css[:css.index("}")]).group(1))
        assert size >= 16, (rule, size)
    assert lesson._fit_screens([(725, 720, 16, 80)], 14)          # 725 px on 720, smallest text 16 px


def test_the_list_components_offer_a_lead_in_line():
    """Run 5db815cef571 left out "There are 4 basic tasks in designing a security service:", since
    the steps component did not offer a lead in line, so the model had nowhere to put it."""
    for name in ("key_points", "steps", "flip_cards", "table"):
        assert LEAD in lesson.COMPONENTS[name][1], name


LEAD = '"text": "a lead in line written on the slide, only if the slide has one"'


def test_the_lead_in_line_must_be_the_slides_own():
    """Run 97ba95d27d7f: offered a lead in line, the model wrote its own for three key points sections
    ("Why security is difficult to achieve in practice:"), which failed as added text."""
    for name in ("key_points", "steps", "flip_cards", "table"):
        assert "only if the slide has one" in lesson.COMPONENTS[name][1], name


# ------------------------------------------------------------------ run 8badce5a4fb2
def lesson_result(sections: list[dict], elements: list) -> dict:
    from pipeline import knobs as knob_defs
    from pipeline.schemas import SlideIR
    slide = SlideIR(number=16, title="Security Trends", elements=elements)
    knobs = knob_defs.validate({"output_mode": "lesson", "lesson_components": list(lesson.COMPONENTS)})
    return lesson.evaluate(json.dumps({"title": "Trends", "sections": sections}), [slide], THEME, knobs, None, False, {})


def statuses(result: dict) -> dict:
    return {check["name"]: check for check in result["checks"]}


def test_a_lead_in_line_that_is_not_on_the_slides_is_left_out_and_named():
    """Run 8badce5a4fb2: lead lines the model wrote itself ("Topics considered in this section include:")
    came back in run after run, with clearer prompts and repairs."""
    from pipeline.schemas import Paragraph, SlideElement
    body = SlideElement(id="b", kind="text", text="X.800 standard.", paragraphs=[Paragraph(text="X.800 standard.", bullet=True)])
    result = lesson_result([{"component": "key_points", "heading": "Summary", "source_slides": [16],
                             "text": "Topics considered in this section include:", "items": ["X.800 standard."]}], [body])
    found = statuses(result)
    assert "Topics considered" not in result["html"] and found["added_text"]["status"] == "pass"
    assert found["format"]["status"] == "warn" and "Topics considered" in found["format"]["findings"][0]["detail"]


def test_a_lead_in_line_from_the_slide_stays():
    from pipeline.schemas import Paragraph, SlideElement
    lines = ["Have considered:", "X.800 standard."]
    body = SlideElement(id="b", kind="text", text="\n".join(lines), paragraphs=[Paragraph(text=t, bullet=True) for t in lines])
    result = lesson_result([{"component": "key_points", "heading": "Summary", "source_slides": [16], "reason": "test",
                             "text": "Have considered:", "items": ["X.800 standard."]}], [body])
    assert "Have considered:" in result["html"] and statuses(result)["format"]["status"] == "pass"


TABLE = " | Product Name | Count\n1 | Linux Kernel | 1705\n2 | Windows Server | 400"


def test_a_dropped_rank_column_is_put_back_from_the_slide():
    """Slides 16 and 17 lost their rank column in four runs, also after the repair was told so."""
    from pipeline.schemas import SlideElement
    result = lesson_result([{"component": "table", "heading": "Security Trends", "source_slides": [16],
                             "headers": ["Product Name", "Count"],
                             "rows": [["Linux Kernel", "1705"], ["Windows Server", "400"]]}],
                           [SlideElement(id="t", kind="table", text=TABLE)])
    table = result["spec"]["sections"][0]
    assert table["headers"] == ["", "Product Name", "Count"] and table["rows"][0] == ["1", "Linux Kernel", "1705"]
    found = statuses(result)
    assert found["lost_text"]["status"] == "pass", found["lost_text"]["findings"]
    assert found["format"]["status"] == "warn" and "rank" in found["format"]["findings"][0]["detail"]


def test_a_table_whose_rows_do_not_match_the_slide_is_not_touched():
    from pipeline.schemas import SlideElement
    result = lesson_result([{"component": "table", "heading": "Security Trends", "source_slides": [16],
                             "headers": ["Product Name", "Count"], "rows": [["Linux Kernel", "9999"]]}],
                           [SlideElement(id="t", kind="table", text=TABLE)])
    assert result["spec"]["sections"][0]["headers"] == ["Product Name", "Count"]
