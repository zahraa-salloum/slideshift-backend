"""Tests for lesson mode: the planner's output is parsed, rendered and checked.

The rule under test is the same as everywhere else in the project: the model
decides what to show and how to group it, and it can not add content, drop
content or change a color without a check noticing.
"""
import json

import pytest

from pipeline import knobs as knob_defs
from pipeline import lesson
from pipeline.checks import LayoutChecker
from pipeline.checks.lesson_text import Source, role_segments
from pipeline.schemas import SlideElement, SlideIR, Theme

THEME = Theme(primary="#840132", accent="#F2A541", background="#FFFFFF", text="#1A1A1A")
SLIDES = [
    SlideIR(number=1, title="Sorting", elements=[
        SlideElement(id="a", kind="title", text="Sorting"),
        SlideElement(id="b", kind="text", text="A stable sort keeps equal elements in their original order"),
        SlideElement(id="c", kind="text", text="Bubble sort compares neighbours and swaps them"),
        SlideElement(id="d", kind="text", text="Merge sort splits the list and merges the halves"),
    ]),
]
ALL = list(lesson.COMPONENTS)


def plan(*sections: dict, title: str = "Sorting") -> str:
    return json.dumps({"title": title, "subtitle": "", "sections": list(sections)})


GOOD = plan(
    {"component": "callout", "heading": "Stability", "source_slides": [1], "reason": "A definition.",
     "text": "A stable sort keeps equal elements in their original order"},
    {"component": "cards", "heading": "Two algorithms", "source_slides": [1], "reason": "Parallel items.",
     "items": [{"title": "Bubble sort", "text": "compares neighbours and swaps them"},
               {"title": "Merge sort", "text": "splits the list and merges the halves"}]},
)


@pytest.fixture(scope="module")
def browser():
    with LayoutChecker() as checker:
        yield checker


def run(reply: str, browser, **overrides) -> dict:
    knobs = knob_defs.validate({"lesson_components": ALL, **overrides})
    outcome = lesson.evaluate(reply, SLIDES, THEME, knobs, browser, False)
    return {check["name"]: check for check in outcome["checks"]} | {"_html": outcome["html"]}


def test_good_plan_passes_every_check(browser):
    checks = run(GOOD, browser)
    for name, check in checks.items():
        if name != "_html":
            assert check["status"] in ("pass", "skipped"), check


def test_the_model_can_regroup_content_without_losing_it(browser):
    # One slide became two sections with different components, and nothing was lost.
    checks = run(GOOD, browser)
    assert checks["lost_text"]["status"] == "pass"
    assert 'data-component="callout"' in checks["_html"] and 'data-component="cards"' in checks["_html"]


def test_invented_content_is_caught(browser):
    reply = plan(*json.loads(GOOD)["sections"],
                 {"component": "text", "heading": "History", "source_slides": [1], "reason": "Context.",
                  "text": "Quick sort was invented by Tony Hoare in 1959 while he was a visiting student."})
    assert run(reply, browser)["added_text"]["status"] == "fail"


def test_changed_number_in_a_lesson_is_caught():
    slides = [SlideIR(number=1, title="History", elements=[
        SlideElement(id="a", kind="title", text="History"),
        SlideElement(id="b", kind="text", text="Bubble sort was first analysed in 1956 by Edward Friend")])]
    reply = plan({"component": "callout", "heading": "Lecture 2 history", "source_slides": [1], "reason": "One fact.",
                  "text": "Bubble sort was first analysed in 1957 by Edward Friend"})
    knobs = knob_defs.validate({"lesson_components": ALL})
    checks = {check["name"]: check for check in lesson.evaluate(reply, slides, THEME, knobs, None, False)["checks"]}
    assert [finding["kind"] for finding in checks["added_text"]["findings"]] == ["changed_number"]
    assert any(finding["kind"] == "lost_number" for finding in checks["lost_text"]["findings"])
    assert checks["lost_text"]["closeness"]["numbers"] == 0.0


def test_lesson_table_rows_must_be_even():
    reply = plan({"component": "table", "heading": "Sorts", "source_slides": [1], "reason": "Data.",
                  "headers": ["Name", "Idea"], "rows": [["Bubble sort", "compares neighbours"], ["Merge sort"]]})
    parsed, problems = lesson.parse_plan(reply, ALL)
    assert parsed is None and any("same number of cells" in problem for problem in problems)


def test_quiz_answer_not_from_the_slides_is_flagged(browser):
    quiz = {"component": "quiz", "heading": "Check", "source_slides": [1], "reason": "Practice.",
            "questions": [{"question": "Which sort compares neighbours?", "options": ["Bubble sort", "Heap sort"],
                           "answer_index": 1, "explanation": ""}]}
    checks = run(plan(*json.loads(GOOD)["sections"], quiz), browser)
    assert any(finding["kind"] == "quiz_answer" and "Heap sort" in finding["detail"]
               for finding in checks["ai_text"]["findings"])
    assert checks["ai_text"]["status"] == "warn"
    quiz["questions"][0]["answer_index"] = 0
    checks = run(plan(*json.loads(GOOD)["sections"], quiz), browser)
    assert not any(finding["kind"] == "quiz_answer" for finding in checks["ai_text"]["findings"])


def test_dropped_content_is_caught(browser):
    reply = plan(json.loads(GOOD)["sections"][0])
    checks = run(reply, browser)
    assert checks["lost_text"]["status"] == "fail"
    assert len(checks["lost_text"]["findings"]) == 2


def test_long_heading_can_not_smuggle_content(browser):
    section = dict(json.loads(GOOD)["sections"][0],
                   heading="Remember that quick sort is always the fastest algorithm for every input you will ever meet")
    reply = plan(section, json.loads(GOOD)["sections"][1])
    assert run(reply, browser)["added_text"]["status"] == "fail"


FLIP = plan(
    {"component": "callout", "heading": "Stability", "source_slides": [1], "reason": "A definition.",
     "text": "A stable sort keeps equal elements in their original order"},
    {"component": "flip_cards", "heading": "Two algorithms", "source_slides": [1], "reason": "Terms.",
     "items": [{"title": "Bubble sort", "text": "compares neighbours and swaps them"},
               {"title": "Merge sort", "text": "A divide and conquer method that runs in n log n time."}]},
    {"component": "text", "heading": "", "source_slides": [1], "reason": "The rest.",
     "text": "Merge sort splits the list and merges the halves"},
)


def test_ai_explanation_fails_when_not_allowed(browser):
    checks = run(FLIP, browser, ai_explanations=False)
    assert checks["added_text"]["status"] == "fail"
    assert "AI added" not in checks["_html"]


def test_ai_explanation_is_labelled_and_listed_when_allowed(browser):
    checks = run(FLIP, browser, ai_explanations=True)
    assert checks["added_text"]["status"] == "pass"
    assert checks["ai_text"]["status"] == "warn"            # needs lecturer approval, not a failure
    assert checks["_html"].count("AI added") == 1           # only the invented definition is labelled


def test_unticked_component_is_rejected(browser):
    quiz = plan(*json.loads(GOOD)["sections"],
                {"component": "quiz", "heading": "Check", "source_slides": [1], "reason": "Self test.",
                 "questions": [{"question": "Which sort is stable?", "options": ["Bubble sort", "None"],
                                "answer_index": 0, "explanation": "A stable sort keeps equal elements in order."}]})
    without = lesson.parse_plan(quiz, [name for name in ALL if name != "quiz"])
    assert without[0] is None and "not in the allowed list" in without[1][0]
    checks = run(quiz, browser)
    assert checks["added_text"]["status"] == "pass" and checks["ai_text"]["status"] == "warn"


@pytest.mark.parametrize("section", [
    {"component": "text", "text": "Bubble sort compares neighbours and swaps them"},
    {"component": "key_points", "items": ["Bubble sort compares neighbours", {"text": "Merge sort", "sub": ["splits the list"]}]},
    {"component": "reveal", "items": [{"text": "Bubble sort", "detail": "compares neighbours and swaps them"}]},
    {"component": "tabs", "groups": [{"label": "Bubble", "items": ["compares neighbours"]},
                                     {"label": "Merge", "items": ["splits the list"]}]},
    {"component": "steps", "items": [{"title": "Merge sort", "text": "splits the list"}, {"text": "merges the halves"}]},
    {"component": "compare", "groups": [{"label": "Bubble sort", "items": ["swaps them"]},
                                        {"label": "Merge sort", "items": ["merges the halves"]}]},
    {"component": "table", "headers": ["Sort", "Idea"], "rows": [["Bubble sort", "swaps"], ["Merge sort", "merges"]]},
    {"component": "quote", "text": "A stable sort keeps equal elements", "attribution": "Sorting"},
])
def test_every_component_renders_in_theme_and_fits_all_widths(section, browser):
    checks = run(plan({"heading": "Sorting", "source_slides": [1], "reason": "test", **section}), browser)
    assert checks["format"]["status"] == "pass", checks["format"]
    assert checks["colors"]["status"] == "pass", checks["colors"]
    assert checks["added_text"]["status"] == "pass", checks["added_text"]
    assert checks["layout"]["status"] in ("pass", "skipped"), checks["layout"]


def test_plan_text_is_escaped():
    section = {"component": "text", "heading": "<script>alert(1)</script>", "source_slides": [1], "reason": "x",
               "text": "<img src=x onerror=alert(1)>"}
    knobs = knob_defs.validate({"lesson_components": ALL})
    html = lesson.evaluate(plan(section), SLIDES, THEME, knobs, None, False)["html"]
    assert "<script>alert(1)</script>" not in html and "<img src=x" not in html


def test_broken_plans_are_format_failures():
    knobs = knob_defs.validate({})
    for reply in ("", "Here is your lesson!", '{"title": "x", "sections": [', '{"title": "x", "sections": []}',
                  plan({"component": "pie_chart", "heading": "x"})):
        outcome = lesson.evaluate(reply, SLIDES, THEME, knobs, None, False)
        assert outcome["html"] is None and outcome["checks"][0]["status"] == "fail", reply


def test_roles_and_regrouped_wording():
    source = Source(["Protection encompasses confidentiality, integrity and availability."], 0.85)
    assert source.covers("What does protection encompass")       # plural and joining words do not matter
    assert not source.covers("Information is kept private")
    segments = role_segments('<h2><span data-role="ui">1</span><span data-role="heading">Goals</span></h2>'
                             '<p>integrity</p><div data-role="ai"><p>new text</p></div>')
    assert segments == [("1", "ui"), ("Goals", "heading"), ("integrity", ""), ("new text", "ai")]


def test_list_wording_and_replaced_titles_do_not_fail(browser):
    # From the first real run: a sentence turned into a list lost only "include" and "as well as",
    # and the slide title was replaced by the lesson title. Neither is lost content.
    slides = [SlideIR(number=1, title="Chapter 1 Introduction", elements=[
        SlideElement(id="a", kind="title", text="Chapter 1 Introduction"),
        SlideElement(id="b", kind="text", text="Methods of protection include organizational policies and "
                     "procedures, as well as technical means such as encryption and secure communications protocols."),
    ])]
    reply = plan({"component": "key_points", "heading": "Methods of Protection", "source_slides": [1], "reason": "x",
                  "items": ["organizational policies and procedures",
                            "technical means such as encryption and secure communications protocols"]},
                 title="Cybersecurity")
    outcome = lesson.evaluate(reply, slides, THEME, knob_defs.validate({}), browser, False)
    lost = next(check for check in outcome["checks"] if check["name"] == "lost_text")
    assert lost["status"] == "pass", lost
    assert [finding["kind"] for finding in lost["findings"]] == ["title"]      # reported, not failed


def test_mock_planner_gives_a_usable_plan(browser):
    import random
    context = {"slides": [slide.model_dump() for slide in SLIDES]}
    knobs = knob_defs.validate({})
    reply = lesson.mock_plan(context, knobs, sloppy=0.0, rng=random.Random(1))
    outcome = lesson.evaluate(reply, SLIDES, THEME, knobs, browser, False)
    assert all(check["status"] in ("pass", "skipped") for check in outcome["checks"]), outcome["checks"]


# ---------------------------------------- points written as text (Llama 4 Scout, run 94662eaf6e7e)
SCOUT_POINTS_AS_TEXT = plan(
    {"component": "key_points", "heading": "Sorting", "source_slides": [1], "reason": "Points.",
     "text": "- A stable sort keeps equal elements in their original order\n"
             "- Bubble sort compares neighbours\nand swaps them\n"
             "  - Merge sort splits the list and merges the halves"})


def test_points_written_as_text_become_items_and_pass(browser):
    parsed, notes = lesson.parse_plan(SCOUT_POINTS_AS_TEXT, ALL)
    assert parsed is not None and notes == ["Points written as text were turned into a list by code in section(s) 1."]
    items = parsed.sections[0].items
    assert [item.text for item in items] == ["A stable sort keeps equal elements in their original order",
                                             "Bubble sort compares neighbours and swaps them"]
    assert items[1].sub == ["Merge sort splits the list and merges the halves"]
    checks = run(SCOUT_POINTS_AS_TEXT, browser)
    assert checks["format"]["status"] == "warn"
    assert all(checks[name]["status"] == "pass" for name in ("colors", "added_text", "lost_text", "layout"))


def test_numbered_lines_keep_their_number_when_points_are_moved():
    items = lesson.points_from_text("1. Confidentiality\n- Data Confidentiality: assures that\n\u25aa Privacy")
    assert [item["text"] for item in items] == ["1. Confidentiality", "Data Confidentiality: assures that", "Privacy"]


def test_the_repair_message_says_where_the_points_went():
    # Cards are not rebuilt by code (each needs a title), so the model is told what to change.
    reply = plan({"component": "cards", "heading": "Sorts", "source_slides": [1], "reason": "Two sorts.",
                  "text": "- Bubble sort: compares neighbours\n- Merge sort: splits the list"})
    parsed, problems = lesson.parse_plan(reply, ALL)
    assert parsed is None and "written in 'text' instead" in problems[0] and "'items'" in problems[0]


# Llama 4 Scout at temperature 0.7, run 0149c38e2dce: every section left out "component". The text
# section had only text, the figure section had "figure": "s7f1", and the key points section put its
# content under a key named after the component. Code fills in the name when the reply makes it clear.
SCOUT_NO_COMPONENT = plan(
    {"heading": "Stability", "text": "A stable sort keeps equal elements in their original order",
     "reason": "A definition.", "source_slides": [1]},
    {"heading": "Two algorithms", "key_points": {"heading": "Main ones", "items": [
        "Bubble sort compares neighbours and swaps them", "Merge sort splits the list and merges the halves"]},
     "reason": "Points.", "source_slides": [1]},
)


def test_missing_component_names_are_filled_in_and_pass(browser):
    parsed, notes = lesson.parse_plan(SCOUT_NO_COMPONENT, ALL)
    assert parsed is not None
    assert notes == ["Missing component names were filled in by code in section(s) 1 (text), 2 (key_points)."]
    assert parsed.sections[1].heading == "Two algorithms"            # the section's own heading is kept
    assert [item.text for item in parsed.sections[1].items][0] == "Bubble sort compares neighbours and swaps them"
    checks = run(SCOUT_NO_COMPONENT, browser)
    assert checks["format"]["status"] == "warn"
    assert all(checks[name]["status"] == "pass" for name in ("colors", "added_text", "lost_text", "layout"))


def test_a_section_with_only_a_figure_becomes_a_figure():
    reply = plan({"heading": "", "figure": "s7f1", "reason": "A figure.", "source_slides": [7]})
    parsed, notes = lesson.parse_plan(reply, ALL)
    assert parsed.sections[0].component == "figure" and parsed.sections[0].figures == ["s7f1"]
    assert "1 (figure)" in notes[0]


def test_a_list_under_a_component_key_becomes_its_items():
    reply = plan({"heading": "Steps", "steps": ["Compare two neighbours", "Swap them"], "source_slides": [1]})
    parsed, _ = lesson.parse_plan(reply, ALL)
    assert parsed.sections[0].component == "steps"
    assert [item.text for item in parsed.sections[0].items] == ["Compare two neighbours", "Swap them"]


def test_an_unclear_section_still_fails():
    # Two component keys, so code can not tell which one was meant. The repair loop gets it.
    reply = plan({"heading": "Sorts", "key_points": {"items": ["a", "b"]}, "steps": ["c", "d"], "source_slides": [1]})
    parsed, problems = lesson.parse_plan(reply, ALL)
    assert parsed is None and "component" in problems[0]


def test_filled_in_names_are_counted_in_the_runs_csv():
    from pipeline import errors
    assert errors.reply_type("Missing component names were filled in by code in section(s) 1 (text).") \
        == "component_named"
